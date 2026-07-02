package repository

import (
	"context"
	"fmt"
	"log"
	"time"

	"roster-service/internal/events"
	"roster-service/internal/messaging"
	pb "roster-service/pb"

	"go.mongodb.org/mongo-driver/bson"
	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"
)

type mongoRepository struct {
	client *mongo.Client
	db     *mongo.Database
	config RetryConfig
}

func NewMongoRepository(client *mongo.Client, db *mongo.Database) Repository {
	return &mongoRepository{
		client: client,
		db:     db,
		config: DefaultRetryConfig(),
	}
}

// withRetry es un helper para ejecutar operaciones con reintentos y exponential backoff
func (r *mongoRepository) withRetry(ctx context.Context, operation func() error) error {
	var err error
	delay := r.config.InitialDelay

	for i := 0; i <= r.config.MaxRetries; i++ {
		err = operation()
		if err == nil {
			return nil
		}

		if i < r.config.MaxRetries {
			log.Printf("Operación fallida, reintentando en %v (intento %d/%d): %v", delay, i+1, r.config.MaxRetries, err)
			select {
			case <-time.After(delay):
				delay *= 2
				if delay > r.config.MaxDelay {
					delay = r.config.MaxDelay
				}
			case <-ctx.Done():
				return ctx.Err()
			}
		}
	}
	return fmt.Errorf("operación fallida tras %d reintentos: %w", r.config.MaxRetries, err)
}

// --- Campeonatos ---

func (r *mongoRepository) CreateChampionship(ctx context.Context, name, date string) (string, error) {
	event, err := messaging.NewOutboxEvent(
		ctx,
		"roster-service",
		messaging.RosterTopic,
		name,
		"gimnasia.roster.championship-created",
		"championship",
		name,
		&events.ChampionshipCreated{ChampionshipId: name, Name: name, Date: date},
	)
	if err != nil {
		return "", err
	}

	err = r.runTransaction(ctx, func(sc mongo.SessionContext) error {
		collection := r.db.Collection("championships")
		if _, err := collection.UpdateMany(sc, bson.M{"active": true}, bson.M{"$set": bson.M{"active": false}}); err != nil {
			return err
		}
		_, err := collection.UpdateOne(
			sc,
			bson.M{"name": name},
			bson.M{
				"$set":         bson.M{"date": date, "active": true, "updated_at": time.Now().UTC()},
				"$setOnInsert": bson.M{"created_at": time.Now().UTC()},
			},
			options.Update().SetUpsert(true),
		)
		if err != nil {
			return err
		}
		return messaging.InsertOutbox(sc, r.db, event)
	})
	return name, err
}

func (r *mongoRepository) ImportRoster(ctx context.Context, req *pb.ImportRosterRequest) (*pb.ImportRosterResponse, error) {
	if req.ImportId == "" || req.Name == "" {
		return nil, fmt.Errorf("import_id and name are required")
	}

	var previous struct {
		ChampionshipID string `bson:"championship_id"`
		Imported       int32  `bson:"imported"`
	}
	err := r.db.Collection("import_operations").FindOne(ctx, bson.M{"import_id": req.ImportId}).Decode(&previous)
	if err == nil {
		return &pb.ImportRosterResponse{
			ChampionshipId: previous.ChampionshipID,
			Imported:       previous.Imported,
			Replayed:       true,
		}, nil
	}
	if err != mongo.ErrNoDocuments {
		return nil, err
	}

	for _, gymnast := range req.Gymnasts {
		if gymnast.Category == "" {
			return nil, fmt.Errorf("category is required for gymnast %s", gymnast.GymnastRut)
		}
		_, err := r.client.Database(req.Name).Collection(gymnast.Category).Indexes().CreateOne(
			ctx,
			mongo.IndexModel{
				Keys:    bson.D{{Key: "gymnast_rut", Value: 1}},
				Options: options.Index().SetUnique(true),
			},
		)
		if err != nil {
			return nil, err
		}
	}

	championshipEvent, err := messaging.NewOutboxEvent(
		ctx,
		"roster-service",
		messaging.RosterTopic,
		req.Name,
		"gimnasia.roster.championship-created",
		"championship",
		req.Name,
		&events.ChampionshipCreated{ChampionshipId: req.Name, Name: req.Name, Date: req.Date},
	)
	if err != nil {
		return nil, err
	}

	gymnastEvents := make([]messaging.OutboxEvent, 0, len(req.Gymnasts))
	for _, gymnast := range req.Gymnasts {
		event, err := messaging.NewOutboxEvent(
			ctx,
			"roster-service",
			messaging.RosterTopic,
			req.Name,
			"gimnasia.roster.gymnast-upserted",
			"gymnast",
			req.Name+":"+gymnast.Category+":"+gymnast.GymnastRut,
			&events.GymnastUpserted{
				ChampionshipId: req.Name,
				Category:       gymnast.Category,
				GymnastRut:     gymnast.GymnastRut,
				GymnastName:    gymnast.GymnastName,
				Club:           gymnast.Club,
				Order:          gymnast.Order,
			},
		)
		if err != nil {
			return nil, err
		}
		gymnastEvents = append(gymnastEvents, event)
	}
	completedEvent, err := messaging.NewOutboxEvent(
		ctx,
		"roster-service",
		messaging.RosterTopic,
		req.Name,
		"gimnasia.roster.roster-import-completed",
		"championship",
		req.Name,
		&events.RosterImportCompleted{
			ChampionshipId: req.Name,
			ImportId:       req.ImportId,
			Imported:       int32(len(req.Gymnasts)),
		},
	)
	if err != nil {
		return nil, err
	}

	err = r.runTransaction(ctx, func(sc mongo.SessionContext) error {
		championships := r.db.Collection("championships")
		if _, err := championships.UpdateMany(sc, bson.M{"active": true}, bson.M{"$set": bson.M{"active": false}}); err != nil {
			return err
		}
		if _, err := championships.UpdateOne(
			sc,
			bson.M{"name": req.Name},
			bson.M{
				"$set":         bson.M{"date": req.Date, "active": true, "updated_at": time.Now().UTC()},
				"$setOnInsert": bson.M{"created_at": time.Now().UTC()},
			},
			options.Update().SetUpsert(true),
		); err != nil {
			return err
		}
		if err := messaging.InsertOutbox(sc, r.db, championshipEvent); err != nil {
			return err
		}

		for index, gymnast := range req.Gymnasts {
			collection := r.client.Database(req.Name).Collection(gymnast.Category)
			if _, err := collection.UpdateOne(
				sc,
				bson.M{"gymnast_rut": gymnast.GymnastRut},
				bson.M{"$set": bson.M{
					"gymnast_name": gymnast.GymnastName,
					"club":         gymnast.Club,
					"order":        gymnast.Order,
				}},
				options.Update().SetUpsert(true),
			); err != nil {
				return err
			}
			if err := messaging.InsertOutbox(sc, r.db, gymnastEvents[index]); err != nil {
				return err
			}
		}

		if _, err := r.db.Collection("import_operations").InsertOne(sc, bson.M{
			"import_id":       req.ImportId,
			"championship_id": req.Name,
			"imported":        int32(len(req.Gymnasts)),
			"created_at":      time.Now().UTC(),
		}); err != nil {
			return err
		}
		return messaging.InsertOutbox(sc, r.db, completedEvent)
	})
	if mongo.IsDuplicateKeyError(err) {
		return r.ImportRoster(ctx, req)
	}
	if err != nil {
		return nil, err
	}
	return &pb.ImportRosterResponse{
		ChampionshipId: req.Name,
		Imported:       int32(len(req.Gymnasts)),
	}, nil
}

func (r *mongoRepository) GetActiveChampionship(ctx context.Context) (*pb.GetActiveChampionshipResponse, error) {
	var resp *pb.GetActiveChampionshipResponse
	err := r.withRetry(ctx, func() error {
		collection := r.db.Collection("championships")
		var championship bson.M
		err := collection.FindOne(ctx, bson.M{"active": true}).Decode(&championship)
		if err != nil {
			return err
		}

		name, _ := championship["name"].(string)
		date, _ := championship["date"].(string)
		resp = &pb.GetActiveChampionshipResponse{
			ChampionshipId: name,
			Name:           name,
			Date:           date,
			Categories:     []string{},
		}
		return nil
	})
	return resp, err
}

// --- Gimnastas ---

func (r *mongoRepository) CreateGymnast(ctx context.Context, req *pb.CreateGymnastRequest) error {
	event, err := messaging.NewOutboxEvent(
		ctx,
		"roster-service",
		messaging.RosterTopic,
		req.ChampionshipId,
		"gimnasia.roster.gymnast-upserted",
		"gymnast",
		req.ChampionshipId+":"+req.Category+":"+req.GymnastRut,
		&events.GymnastUpserted{
			ChampionshipId: req.ChampionshipId,
			Category:       req.Category,
			GymnastRut:     req.GymnastRut,
			GymnastName:    req.GymnastName,
			Club:           req.Club,
			Order:          req.Order,
		},
	)
	if err != nil {
		return err
	}
	return r.runTransaction(ctx, func(sc mongo.SessionContext) error {
		collection := r.client.Database(req.ChampionshipId).Collection(req.Category)
		_, err := collection.UpdateOne(
			sc,
			bson.M{"gymnast_rut": req.GymnastRut},
			bson.M{"$set": bson.M{
				"gymnast_name": req.GymnastName,
				"club":         req.Club,
				"order":        req.Order,
			}},
			options.Update().SetUpsert(true),
		)
		if err != nil {
			return err
		}
		return messaging.InsertOutbox(sc, r.db, event)
	})
}

func (r *mongoRepository) UpdateGymnast(ctx context.Context, req *pb.UpdateGymnastRequest) error {
	event, err := messaging.NewOutboxEvent(
		ctx,
		"roster-service",
		messaging.RosterTopic,
		req.ChampionshipId,
		"gimnasia.roster.gymnast-upserted",
		"gymnast",
		req.ChampionshipId+":"+req.Category+":"+req.GymnastRut,
		&events.GymnastUpserted{
			ChampionshipId: req.ChampionshipId,
			Category:       req.Category,
			GymnastRut:     req.GymnastRut,
			GymnastName:    req.GymnastName,
			Club:           req.Club,
			Order:          req.Order,
		},
	)
	if err != nil {
		return err
	}
	return r.runTransaction(ctx, func(sc mongo.SessionContext) error {
		collection := r.client.Database(req.ChampionshipId).Collection(req.Category)
		filter := bson.M{
			"gymnast_rut": req.GymnastRut,
		}
		update := bson.M{
			"$set": bson.M{
				"gymnast_name": req.GymnastName,
				"club":         req.Club,
				"order":        req.Order,
			},
		}
		if _, err := collection.UpdateOne(sc, filter, update, options.Update().SetUpsert(true)); err != nil {
			return err
		}
		return messaging.InsertOutbox(sc, r.db, event)
	})
}

func (r *mongoRepository) DeleteGymnast(ctx context.Context, rut, championshipID string) error {
	event, err := messaging.NewOutboxEvent(
		ctx,
		"roster-service",
		messaging.RosterTopic,
		championshipID,
		"gimnasia.roster.gymnast-removed",
		"gymnast",
		championshipID+":"+rut,
		&events.GymnastRemoved{ChampionshipId: championshipID, GymnastRut: rut},
	)
	if err != nil {
		return err
	}
	return r.runTransaction(ctx, func(sc mongo.SessionContext) error {
		db := r.client.Database(championshipID)
		collections, err := db.ListCollectionNames(sc, bson.M{})
		if err != nil {
			return err
		}

		for _, collName := range collections {
			if collName == "jueces" {
				continue
			}
			result, err := db.Collection(collName).DeleteOne(sc, bson.M{"gymnast_rut": rut})
			if err != nil {
				return err
			}
			if result.DeletedCount > 0 {
				return messaging.InsertOutbox(sc, r.db, event)
			}
		}
		return nil
	})
}

func (r *mongoRepository) GetGymnastsByCategory(ctx context.Context, championshipID, category string) ([]*pb.Gymnast, error) {
	var gymnasts []*pb.Gymnast
	err := r.withRetry(ctx, func() error {
		collection := r.client.Database(championshipID).Collection(category)
		cursor, err := collection.Find(ctx, bson.M{})
		if err != nil {
			return err
		}
		defer cursor.Close(ctx)

		gymnasts = nil
		for cursor.Next(ctx) {
			var doc bson.M
			if err := cursor.Decode(&doc); err != nil {
				continue
			}
			gymnast := &pb.Gymnast{
				GymnastRut:  getString(doc, "gymnast_rut"),
				GymnastName: getString(doc, "gymnast_name"),
				Club:        getString(doc, "club"),
				Order:       getInt32(doc, "order"),
			}
			gymnasts = append(gymnasts, gymnast)
		}
		return nil
	})
	return gymnasts, err
}

func (r *mongoRepository) GetCategoriesByChampionship(ctx context.Context, championshipID string) ([]string, error) {
	var categories []string
	err := r.withRetry(ctx, func() error {
		collectionNames, err := r.client.Database(championshipID).ListCollectionNames(ctx, bson.M{})
		if err != nil {
			return err
		}

		categories = nil
		for _, name := range collectionNames {
			if name != "jueces" {
				categories = append(categories, name)
			}
		}
		return nil
	})
	return categories, err
}

// --- Jueces ---

func (r *mongoRepository) CreateJudge(ctx context.Context, req *pb.CreateJudgeRequest) error {
	event, err := messaging.NewOutboxEvent(
		ctx,
		"roster-service",
		messaging.RosterTopic,
		req.ChampionshipId,
		"gimnasia.roster.judge-assignment-changed",
		"judge-assignment",
		req.ChampionshipId+":"+req.Rut,
		&events.JudgeAssignmentChanged{
			ChampionshipId: req.ChampionshipId,
			JudgeRut:       req.Rut,
			Role:           req.Rol,
			Banca:          req.Banca,
		},
	)
	if err != nil {
		return err
	}
	return r.runTransaction(ctx, func(sc mongo.SessionContext) error {
		collection := r.client.Database(req.ChampionshipId).Collection("jueces")
		_, err := collection.UpdateOne(
			sc,
			bson.M{"rut": req.Rut},
			bson.M{"$set": bson.M{"rol": req.Rol, "banca": req.Banca}},
			options.Update().SetUpsert(true),
		)
		if err != nil {
			return err
		}
		return messaging.InsertOutbox(sc, r.db, event)
	})
}

func (r *mongoRepository) UpdateJudge(ctx context.Context, req *pb.UpdateJudgeRequest) error {
	return r.CreateJudge(ctx, &pb.CreateJudgeRequest{
		Rut: req.JudgeRut, Rol: req.Rol, Banca: req.Banca, ChampionshipId: req.ChampionshipId,
	})
}

func (r *mongoRepository) DeleteJudge(ctx context.Context, rut, championshipID string) error {
	event, err := messaging.NewOutboxEvent(
		ctx,
		"roster-service",
		messaging.RosterTopic,
		championshipID,
		"gimnasia.roster.judge-assignment-removed",
		"judge-assignment",
		championshipID+":"+rut,
		&events.JudgeAssignmentRemoved{
			ChampionshipId: championshipID,
			JudgeRut:       rut,
		},
	)
	if err != nil {
		return err
	}
	return r.runTransaction(ctx, func(sc mongo.SessionContext) error {
		collection := r.client.Database(championshipID).Collection("jueces")
		filter := bson.M{
			"rut": rut,
		}
		result, err := collection.DeleteOne(sc, filter)
		if err != nil || result.DeletedCount == 0 {
			return err
		}
		return messaging.InsertOutbox(sc, r.db, event)
	})
}

func (r *mongoRepository) GetJudgeRoleByRut(ctx context.Context, rut, championshipID string) (string, int32, error) {
	var rol string
	var banca int32
	err := r.withRetry(ctx, func() error {
		collection := r.client.Database(championshipID).Collection("jueces")
		filter := bson.M{
			"rut": rut,
		}
		var judge bson.M
		err := collection.FindOne(ctx, filter).Decode(&judge)
		if err != nil {
			return err
		}

		rol = getString(judge, "rol")
		banca = getInt32(judge, "banca")
		return nil
	})
	return rol, banca, err
}

func (r *mongoRepository) GetJudgeBanca(ctx context.Context, rut, championshipID string) (int32, error) {
	var banca int32
	err := r.withRetry(ctx, func() error {
		collection := r.client.Database(championshipID).Collection("jueces")
		filter := bson.M{
			"rut": rut,
		}
		var judge bson.M
		err := collection.FindOne(ctx, filter).Decode(&judge)
		if err != nil {
			return err
		}
		banca = getInt32(judge, "banca")
		return nil
	})
	return banca, err
}

func (r *mongoRepository) GetJudgesByChampionship(ctx context.Context, championshipID string) ([]*pb.Judge, error) {
	var judges []*pb.Judge
	err := r.withRetry(ctx, func() error {
		collection := r.client.Database(championshipID).Collection("jueces")
		cursor, err := collection.Find(ctx, bson.M{})
		if err != nil {
			return err
		}
		defer cursor.Close(ctx)

		judges = nil
		for cursor.Next(ctx) {
			var doc bson.M
			if err := cursor.Decode(&doc); err != nil {
				continue
			}
			judges = append(judges, &pb.Judge{
				Rut:   getString(doc, "rut"),
				Rol:   getString(doc, "rol"),
				Banca: getInt32(doc, "banca"),
			})
		}
		return nil
	})
	return judges, err
}

func (r *mongoRepository) Ping(ctx context.Context) error {
	return r.client.Ping(ctx, nil)
}

// --- Helpers ---

func (r *mongoRepository) runTransaction(ctx context.Context, operation func(mongo.SessionContext) error) error {
	session, err := r.client.StartSession()
	if err != nil {
		return err
	}
	defer session.EndSession(ctx)

	return r.withRetry(ctx, func() error {
		_, err := session.WithTransaction(ctx, func(sc mongo.SessionContext) (interface{}, error) {
			if err := operation(sc); err != nil {
				return nil, err
			}
			return nil, nil
		})
		return err
	})
}

func getString(doc bson.M, key string) string {
	val, ok := doc[key].(string)
	if !ok {
		return ""
	}
	return val
}

func getInt32(doc bson.M, key string) int32 {
	if val, ok := doc[key].(int32); ok {
		return val
	}
	if val, ok := doc[key].(int64); ok {
		return int32(val)
	}
	if val, ok := doc[key].(int); ok {
		return int32(val)
	}
	if val, ok := doc[key].(float64); ok {
		return int32(val)
	}
	return 0
}
