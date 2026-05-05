package repository

import (
	"context"
	"fmt"
	"io"
	"log"
	"time"

	"scoring-service/internal/config"
	"scoring-service/internal/model"

	"go.mongodb.org/mongo-driver/bson"
	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"
)

// Repository handles all MongoDB operations for the scoring service.
type Repository struct {
	client    *mongo.Client
	scoringDB *mongo.Database
	config    *config.Config
}

// New creates a new Repository with the given MongoDB client and config.
func New(client *mongo.Client, cfg *config.Config) *Repository {
	return &Repository{
		client:    client,
		scoringDB: client.Database(cfg.DBName),
		config:    cfg,
	}
}

// Client returns the MongoDB client (used for creating championship databases).
func (r *Repository) Client() *mongo.Client {
	return r.client
}

// ScoringDB returns the scoring database (for public_gymnasts collection).
func (r *Repository) ScoringDB() *mongo.Database {
	return r.scoringDB
}

// withRetry executes an operation with exponential backoff retry on transient errors.
func (r *Repository) withRetry(ctx context.Context, operation func() error) error {
	var lastErr error
	for attempt := 0; attempt < r.config.MongoMaxRetries; attempt++ {
		err := operation()
		if err == nil {
			return nil
		}
		if !isTransientError(err) {
			return err
		}
		lastErr = err
		wait := time.Duration(r.config.MongoRetryBackoffBase) * time.Millisecond
		wait *= time.Duration(1 << uint(attempt))
		log.Printf("[RETRY] MongoDB transient error (attempt %d/%d), retrying in %v: %v",
			attempt+1, r.config.MongoMaxRetries, wait, err)
		select {
		case <-time.After(wait):
		case <-ctx.Done():
			return ctx.Err()
		}
	}
	return fmt.Errorf("after %d retries: %w", r.config.MongoMaxRetries, lastErr)
}

// isTransientError determines if an error is retryable.
func isTransientError(err error) bool {
	if err == nil {
		return false
	}
	if err == io.EOF {
		return true
	}
	if err == context.DeadlineExceeded {
		return true
	}
	// MongoDB network/connection errors
	errStr := err.Error()
	transientKeywords := []string{
		"connection refused",
		"no reachable servers",
		"network error",
		"connection reset",
		"i/o timeout",
		"temporary failure",
	}
	for _, kw := range transientKeywords {
		if contains(errStr, kw) {
			return true
		}
	}
	return false
}

func contains(s, substr string) bool {
	return len(s) >= len(substr) && searchSubstring(s, substr)
}

func searchSubstring(s, substr string) bool {
	for i := 0; i <= len(s)-len(substr); i++ {
		if s[i:i+len(substr)] == substr {
			return true
		}
	}
	return false
}

// InitializeChampionship creates a championship database with categories and gymnasts.
func (r *Repository) InitializeChampionship(ctx context.Context, championship string, categories map[string][]model.GymnastDocument) error {
	championshipDB := r.client.Database(championship)

	for catName, gymnasts := range categories {
		collection := championshipDB.Collection(catName)

		indexModel := mongo.IndexModel{
			Keys: bson.D{{Key: "gymnast_rut", Value: 1}},
		}
		_, err := collection.Indexes().CreateOne(ctx, indexModel)
		if err != nil {
			log.Printf("[REPO] Error creating index for %s: %v", catName, err)
		}

		docs := make([]interface{}, len(gymnasts))
		for i, g := range gymnasts {
			docs[i] = g
		}

		if len(docs) > 0 {
			err = r.withRetry(ctx, func() error {
				_, err := collection.InsertMany(ctx, docs)
				return err
			})
			if err != nil {
				log.Printf("[REPO] Error inserting gymnasts for %s: %v", catName, err)
			}
		}
	}
	return nil
}

// StoreScore updates a score field for a gymnast.
func (r *Repository) StoreScore(ctx context.Context, championship, category, gymnastRut, role string, value float64) error {
	collection := r.client.Database(championship).Collection(category)
	filter := bson.M{"gymnast_rut": gymnastRut}

	var updateDoc bson.M
	switch role {
	case "db":
		updateDoc = bson.M{"$set": bson.M{"db": value}}
	case "da":
		updateDoc = bson.M{"$set": bson.M{"da": value}}
	case "a":
		updateDoc = bson.M{"$push": bson.M{"a": value}}
	case "e":
		updateDoc = bson.M{"$push": bson.M{"e": value}}
	case "desc":
		updateDoc = bson.M{"$set": bson.M{"descuento": value}}
	default:
		return fmt.Errorf("unknown role: %s", role)
	}

	return r.withRetry(ctx, func() error {
		_, err := collection.UpdateOne(ctx, filter, updateDoc)
		return err
	})
}

// UpdateScore updates a specific score field (with index for arrays).
func (r *Repository) UpdateScore(ctx context.Context, championship, category, gymnastRut, role string, index int32, value float64) error {
	collection := r.client.Database(championship).Collection(category)
	filter := bson.M{"gymnast_rut": gymnastRut}

	var updateDoc bson.M
	switch role {
	case "db":
		updateDoc = bson.M{"$set": bson.M{"db": value}}
	case "da":
		updateDoc = bson.M{"$set": bson.M{"da": value}}
	case "desc":
		updateDoc = bson.M{"$set": bson.M{"descuento": value}}
	case "a":
		updateDoc = bson.M{"$set": bson.M{fmt.Sprintf("a.%d", index): value}}
	case "e":
		updateDoc = bson.M{"$set": bson.M{fmt.Sprintf("e.%d", index): value}}
	default:
		return fmt.Errorf("unknown role: %s", role)
	}

	return r.withRetry(ctx, func() error {
		_, err := collection.UpdateOne(ctx, filter, updateDoc)
		return err
	})
}

// GetGymnast retrieves a gymnast document.
func (r *Repository) GetGymnast(ctx context.Context, championship, category, gymnastRut string) (*model.GymnastDocument, error) {
	collection := r.client.Database(championship).Collection(category)
	var doc model.GymnastDocument

	err := r.withRetry(ctx, func() error {
		return collection.FindOne(ctx, bson.M{"gymnast_rut": gymnastRut}).Decode(&doc)
	})
	if err != nil {
		return nil, err
	}
	return &doc, nil
}

// GetAllGymnasts retrieves all gymnasts in a category.
func (r *Repository) GetAllGymnasts(ctx context.Context, championship, category string) ([]model.GymnastDocument, error) {
	collection := r.client.Database(championship).Collection(category)

	var docs []model.GymnastDocument
	err := r.withRetry(ctx, func() error {
		cursor, err := collection.Find(ctx, bson.M{})
		if err != nil {
			return err
		}
		defer cursor.Close(ctx)
		return cursor.All(ctx, &docs)
	})
	return docs, err
}

// UpdateTotal updates the total score for a gymnast.
func (r *Repository) UpdateTotal(ctx context.Context, championship, category, gymnastRut string, total float64) error {
	collection := r.client.Database(championship).Collection(category)
	return r.withRetry(ctx, func() error {
		_, err := collection.UpdateOne(ctx,
			bson.M{"gymnast_rut": gymnastRut},
			bson.M{"$set": bson.M{"total": total}})
		return err
	})
}

// SetGymnastDisplay sets the active gymnast in global_db.
func (r *Repository) SetGymnastDisplay(ctx context.Context, gymnastRut, category, championship string, banca int32) error {
	collection := r.client.Database("global_db").Collection("gimnasta_activa")
	return r.withRetry(ctx, func() error {
		_, err := collection.UpdateOne(ctx,
			bson.M{},
			bson.M{"$set": bson.M{
				"rut":          gymnastRut,
				"banca":        banca,
				"category":     category,
				"championship": championship,
				"updated_at":   time.Now().Format(time.RFC3339),
			}},
			options.Update().SetUpsert(true))
		return err
	})
}

// GetActiveGymnastByCategory retrieves the active gymnast for a category.
func (r *Repository) GetActiveGymnastByCategory(ctx context.Context, category string) (*model.GymnastActive, error) {
	collection := r.client.Database("global_db").Collection("gimnasta_activa")
	var doc model.GymnastActive

	err := r.withRetry(ctx, func() error {
		return collection.FindOne(ctx, bson.M{"category": category}).Decode(&doc)
	})
	if err != nil {
		return nil, err
	}
	return &doc, nil
}

// GetActiveGymnastByBanca retrieves the active gymnast for a banca.
func (r *Repository) GetActiveGymnastByBanca(ctx context.Context, banca int32) (*model.GymnastActive, error) {
	collection := r.client.Database("global_db").Collection("gimnasta_activa")
	var doc model.GymnastActive

	err := r.withRetry(ctx, func() error {
		return collection.FindOne(ctx, bson.M{"banca": banca}).Decode(&doc)
	})
	if err != nil {
		return nil, err
	}
	return &doc, nil
}

// SetPublicGymnast marks a gymnast as public.
func (r *Repository) SetPublicGymnast(ctx context.Context, championship, category, gymnastRut string) (string, error) {
	collection := r.scoringDB.Collection("public_gymnasts")
	now := time.Now().Format(time.RFC3339)

	err := r.withRetry(ctx, func() error {
		_, err := collection.UpdateOne(ctx,
			bson.M{"championship": championship, "category": category, "rut": gymnastRut},
			bson.M{"$set": bson.M{
				"championship": championship,
				"category":     category,
				"rut":          gymnastRut,
				"is_public":    true,
				"updated_at":   now,
			}},
			options.Update().SetUpsert(true))
		return err
	})
	return now, err
}

// SetPrivateGymnast marks a gymnast as private.
func (r *Repository) SetPrivateGymnast(ctx context.Context, championship, category, gymnastRut string) (string, error) {
	collection := r.scoringDB.Collection("public_gymnasts")
	now := time.Now().Format(time.RFC3339)

	err := r.withRetry(ctx, func() error {
		_, err := collection.UpdateOne(ctx,
			bson.M{"championship": championship, "category": category, "rut": gymnastRut},
			bson.M{"$set": bson.M{
				"is_public":  false,
				"updated_at": now,
			}},
			options.Update().SetUpsert(true))
		return err
	})
	return now, err
}

// SetPublicAllGymnasts marks all gymnasts in a championship as public.
func (r *Repository) SetPublicAllGymnasts(ctx context.Context, championship string) (int32, error) {
	collection := r.scoringDB.Collection("public_gymnasts")
	now := time.Now().Format(time.RFC3339)

	var modifiedCount int64
	err := r.withRetry(ctx, func() error {
		result, err := collection.UpdateMany(ctx,
			bson.M{"championship": championship},
			bson.M{"$set": bson.M{
				"is_public":  true,
				"updated_at": now,
			}})
		if err != nil {
			return err
		}
		modifiedCount = result.ModifiedCount
		return nil
	})
	return int32(modifiedCount), err
}

// GetPublicRuts retrieves RUTs of public gymnasts for a championship/category.
func (r *Repository) GetPublicRuts(ctx context.Context, championship, category string) ([]string, error) {
	collection := r.scoringDB.Collection("public_gymnasts")

	var ruts []string
	err := r.withRetry(ctx, func() error {
		cursor, err := collection.Find(ctx, bson.M{
			"championship": championship,
			"category":     category,
			"is_public":    true,
		})
		if err != nil {
			return err
		}
		defer cursor.Close(ctx)
		for cursor.Next(ctx) {
			var doc model.PublicGymnast
			if err := cursor.Decode(&doc); err != nil {
				continue
			}
			ruts = append(ruts, doc.Rut)
		}
		return nil
	})
	return ruts, err
}

// Ping checks if MongoDB is reachable.
func (r *Repository) Ping(ctx context.Context) error {
	return r.client.Ping(ctx, nil)
}
