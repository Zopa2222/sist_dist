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
	db     *mongo.Database
	config RetryConfig
}

func NewMongoRepository(db *mongo.Database) Repository {
	return &mongoRepository{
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
			ChampionshipId: fmt.Sprintf("%v", championship["_id"]),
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
		collection := r.db.Collection("gymnasts")
		doc := bson.M{
			"gymnast_rut":     req.GymnastRut,
			"name":            req.Name,
			"club":            req.Club,
			"category":        req.Category,
			"order":           req.Order,
			"championship_id": req.ChampionshipId,
			"created_at":      time.Now(),
		}
		_, err := collection.InsertOne(ctx, doc)
		return err
	})
}

func (r *mongoRepository) UpdateGymnast(ctx context.Context, req *pb.UpdateGymnastRequest) error {
	return r.withRetry(ctx, func() error {
		collection := r.db.Collection("gymnasts")
		filter := bson.M{
			"gymnast_rut":     req.GymnastRut,
			"championship_id": req.ChampionshipId,
		}
		update := bson.M{
			"$set": bson.M{
				"name":     req.Name,
				"club":     req.Club,
				"category": req.Category,
				"order":    req.Order,
			},
		}
		_, err := collection.UpdateOne(ctx, filter, update)
		return err
	})
}

func (r *mongoRepository) DeleteGymnast(ctx context.Context, rut, championshipID string) error {
	return r.withRetry(ctx, func() error {
		collection := r.db.Collection("gymnasts")
		filter := bson.M{
			"gymnast_rut":     rut,
			"championship_id": championshipID,
		}
		_, err := collection.DeleteOne(ctx, filter)
		return err
	})
}

func (r *mongoRepository) GetGymnastsByCategory(ctx context.Context, championshipID, category string) ([]*pb.Gymnast, error) {
	var gymnasts []*pb.Gymnast
	err := r.withRetry(ctx, func() error {
		collection := r.db.Collection("gymnasts")
		filter := bson.M{
			"championship_id": championshipID,
			"category":        category,
		}
		cursor, err := collection.Find(ctx, filter)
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
				GymnastRut: getString(doc, "gymnast_rut"),
				Name:       getString(doc, "name"),
				Club:       getString(doc, "club"),
				Order:      getInt32(doc, "order"),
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
		collection := r.db.Collection("gymnasts")
		results, err := collection.Distinct(ctx, "category", bson.M{
			"championship_id": championshipID,
		})
		if err != nil {
			return err
		}

		categories = nil
		for _, c := range results {
			if str, ok := c.(string); ok {
				categories = append(categories, str)
			}
		}
		return nil
	})
	return categories, err
}

// --- Jueces ---

func (r *mongoRepository) CreateJudge(ctx context.Context, req *pb.CreateJudgeRequest) error {
	return r.withRetry(ctx, func() error {
		collection := r.db.Collection("judges")
		doc := bson.M{
			"rut":             req.Rut,
			"name":            req.Name,
			"role":            req.Role,
			"banca":           req.Banca,
			"championship_id": req.ChampionshipId,
			"created_at":      time.Now(),
		}
		_, err := collection.InsertOne(ctx, doc)
		return err
	})
}

func (r *mongoRepository) UpdateJudge(ctx context.Context, req *pb.UpdateJudgeRequest) error {
	return r.withRetry(ctx, func() error {
		collection := r.db.Collection("judges")
		filter := bson.M{
			"rut":             req.JudgeRut,
			"championship_id": req.ChampionshipId,
		}
		update := bson.M{
			"$set": bson.M{
				"role":  req.Role,
				"banca": req.Banca,
			},
		}
		_, err := collection.UpdateOne(ctx, filter, update)
		return err
	})
}

func (r *mongoRepository) DeleteJudge(ctx context.Context, rut, championshipID string) error {
	return r.withRetry(ctx, func() error {
		collection := r.db.Collection("judges")
		filter := bson.M{
			"rut":             rut,
			"championship_id": championshipID,
		}
		_, err := collection.DeleteOne(ctx, filter)
		return err
	})
}

func (r *mongoRepository) GetJudgeRoleByRut(ctx context.Context, rut, championshipID string) (pb.JudgeRole, int32, error) {
	var role pb.JudgeRole
	var banca int32
	err := r.withRetry(ctx, func() error {
		collection := r.db.Collection("judges")
		filter := bson.M{
			"rut":             rut,
			"championship_id": championshipID,
		}
		var judge bson.M
		err := collection.FindOne(ctx, filter).Decode(&judge)
		if err != nil {
			return err
		}

		roleVal := getInt32(judge, "role")
		role = pb.JudgeRole(roleVal)
		banca = getInt32(judge, "banca")
		return nil
	})
	return role, banca, err
}

func (r *mongoRepository) GetJudgeBanca(ctx context.Context, rut, championshipID string) (int32, error) {
	var banca int32
	err := r.withRetry(ctx, func() error {
		collection := r.db.Collection("judges")
		filter := bson.M{
			"rut":             rut,
			"championship_id": championshipID,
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
		collection := r.db.Collection("judges")
		cursor, err := collection.Find(ctx, bson.M{"championship_id": championshipID})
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
				Name:  getString(doc, "name"),
				Role:  pb.JudgeRole(getInt32(doc, "role")),
				Banca: getInt32(doc, "banca"),
			})
		}
		return nil
	})
	return judges, err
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
