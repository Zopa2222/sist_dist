package repository

import (
	"context"
	"fmt"
	"log"
	"time"

	pb "roster-service/pb"

	"go.mongodb.org/mongo-driver/bson"
	"go.mongodb.org/mongo-driver/mongo"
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

func (r *mongoRepository) CreateChampionship(ctx context.Context, name string) (string, error) {
	var id string
	err := r.withRetry(ctx, func() error {
		collection := r.db.Collection("championships")
		doc := bson.M{
			"name":       name,
			"created_at": time.Now(),
			"active":     true,
		}
		result, err := collection.InsertOne(ctx, doc)
		if err != nil {
			return err
		}
		id = fmt.Sprintf("%v", result.InsertedID)
		return nil
	})
	return id, err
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
		resp = &pb.GetActiveChampionshipResponse{
			ChampionshipId: name,
			Name:           name,
			Date:           time.Now().Format("2006-01-02"),
			Categories:     []string{},
		}
		return nil
	})
	return resp, err
}

// --- Gimnastas ---

func (r *mongoRepository) CreateGymnast(ctx context.Context, req *pb.CreateGymnastRequest) error {
	return r.withRetry(ctx, func() error {
		collection := r.client.Database(req.ChampionshipId).Collection(req.Category)
		doc := bson.M{
			"gymnast_rut":  req.GymnastRut,
			"gymnast_name": req.GymnastName,
			"club":         req.Club,
			"order":        req.Order,
		}
		_, err := collection.InsertOne(ctx, doc)
		return err
	})
}

func (r *mongoRepository) UpdateGymnast(ctx context.Context, req *pb.UpdateGymnastRequest) error {
	return r.withRetry(ctx, func() error {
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
		_, err := collection.UpdateOne(ctx, filter, update)
		return err
	})
}

func (r *mongoRepository) DeleteGymnast(ctx context.Context, rut, championshipID string) error {
	return r.withRetry(ctx, func() error {
		db := r.client.Database(championshipID)
		collections, err := db.ListCollectionNames(ctx, bson.M{})
		if err != nil {
			return err
		}

		for _, collName := range collections {
			if collName == "jueces" {
				continue
			}
			result, err := db.Collection(collName).DeleteOne(ctx, bson.M{"gymnast_rut": rut})
			if err != nil {
				return err
			}
			if result.DeletedCount > 0 {
				return nil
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
	return r.withRetry(ctx, func() error {
		collection := r.client.Database(req.ChampionshipId).Collection("jueces")
		doc := bson.M{
			"rut":   req.Rut,
			"rol":   req.Rol,
			"banca": req.Banca,
		}
		_, err := collection.InsertOne(ctx, doc)
		return err
	})
}

func (r *mongoRepository) UpdateJudge(ctx context.Context, req *pb.UpdateJudgeRequest) error {
	return r.withRetry(ctx, func() error {
		collection := r.client.Database(req.ChampionshipId).Collection("jueces")
		filter := bson.M{
			"rut": req.JudgeRut,
		}
		update := bson.M{
			"$set": bson.M{
				"rol":   req.Rol,
				"banca": req.Banca,
			},
		}
		_, err := collection.UpdateOne(ctx, filter, update)
		return err
	})
}

func (r *mongoRepository) DeleteJudge(ctx context.Context, rut, championshipID string) error {
	return r.withRetry(ctx, func() error {
		collection := r.client.Database(championshipID).Collection("jueces")
		filter := bson.M{
			"rut": rut,
		}
		_, err := collection.DeleteOne(ctx, filter)
		return err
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
