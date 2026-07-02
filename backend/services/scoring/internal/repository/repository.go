package repository

import (
	"context"
	"fmt"
	"io"
	"log"
	"time"

	"scoring-service/internal/config"
	"scoring-service/internal/events"
	"scoring-service/internal/messaging"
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
			Keys:    bson.D{{Key: "gymnast_rut", Value: 1}},
			Options: options.Index().SetUnique(true),
		}
		_, err := collection.Indexes().CreateOne(ctx, indexModel)
		if err != nil {
			log.Printf("[REPO] Error creating index for %s: %v", catName, err)
		}

		for _, gymnast := range gymnasts {
			err = r.withRetry(ctx, func() error {
				_, err := collection.UpdateOne(
					ctx,
					bson.M{"gymnast_rut": gymnast.GymnastRut},
					bson.M{"$setOnInsert": gymnast},
					options.Update().SetUpsert(true),
				)
				return err
			})
			if err != nil {
				return err
			}
		}
	}
	return nil
}

func (r *Repository) GetRosterImportStatus(ctx context.Context, importID string) (bool, int32, string, error) {
	var doc struct {
		Ready          bool   `bson:"ready"`
		Imported       int32  `bson:"imported"`
		ChampionshipID string `bson:"championship_id"`
	}
	err := r.scoringDB.Collection("roster_imports").
		FindOne(ctx, bson.M{"import_id": importID}).
		Decode(&doc)
	if err == mongo.ErrNoDocuments {
		return false, 0, "", nil
	}
	return doc.Ready, doc.Imported, doc.ChampionshipID, err
}

// SubmitScorecard atomically stores the complete scorecard, records the
// idempotency key, and appends the integration event to the outbox.
func (r *Repository) SubmitScorecard(
	ctx context.Context,
	championship string,
	category string,
	gymnastRut string,
	db float64,
	da float64,
	a []float64,
	e []float64,
	desc float64,
	total float64,
	idempotencyKey string,
) (*model.GymnastDocument, bool, error) {
	if idempotencyKey == "" {
		return nil, false, fmt.Errorf("idempotency key is required")
	}

	aggregateID := championship + ":" + category + ":" + gymnastRut
	outboxEvent, err := messaging.NewOutboxEvent(
		ctx,
		"scoring-service",
		messaging.ScoringTopic,
		aggregateID,
		"gimnasia.scoring.scorecard-updated",
		"scorecard",
		aggregateID,
		&events.ScorecardUpdated{
			ChampionshipId: championship,
			Category:       category,
			GymnastRut:     gymnastRut,
			Db:             db,
			Da:             da,
			A:              a,
			E:              e,
			Deduction:      desc,
			Total:          total,
		},
	)
	if err != nil {
		return nil, false, err
	}

	var result model.GymnastDocument
	replayed := false
	err = r.runTransaction(ctx, func(sc mongo.SessionContext) error {
		commands := r.scoringDB.Collection("processed_commands")
		err := commands.FindOne(sc, bson.M{"idempotency_key": idempotencyKey}).Err()
		if err == nil {
			replayed = true
			return r.client.Database(championship).Collection(category).
				FindOne(sc, bson.M{"gymnast_rut": gymnastRut}).Decode(&result)
		}
		if err != mongo.ErrNoDocuments {
			return err
		}

		collection := r.client.Database(championship).Collection(category)
		update := bson.M{"$set": bson.M{
			"db": db, "da": da, "a": a, "e": e, "desc": desc, "total": total,
		}}
		err = collection.FindOneAndUpdate(
			sc,
			bson.M{"gymnast_rut": gymnastRut},
			update,
			options.FindOneAndUpdate().SetReturnDocument(options.After),
		).Decode(&result)
		if err != nil {
			return err
		}
		if err := messaging.InsertOutbox(sc, r.scoringDB, outboxEvent); err != nil {
			return err
		}
		_, err = commands.InsertOne(sc, bson.M{
			"idempotency_key": idempotencyKey,
			"aggregate_id":    aggregateID,
			"created_at":      time.Now().UTC(),
		})
		return err
	})
	if mongo.IsDuplicateKeyError(err) {
		return r.SubmitScorecard(ctx, championship, category, gymnastRut, db, da, a, e, desc, total, idempotencyKey)
	}
	return &result, replayed, err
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
		updateDoc = bson.M{"$set": bson.M{"desc": value}}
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
		updateDoc = bson.M{"$set": bson.M{"desc": value}}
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
	aggregateID := fmt.Sprintf("%s:%d", championship, banca)
	event, err := messaging.NewOutboxEvent(
		ctx,
		"scoring-service",
		messaging.ScoringTopic,
		aggregateID,
		"gimnasia.scoring.active-gymnast-changed",
		"active-gymnast",
		aggregateID,
		&events.ActiveGymnastChanged{
			ChampionshipId: championship,
			Category:       category,
			GymnastRut:     gymnastRut,
			Banca:          banca,
		},
	)
	if err != nil {
		return err
	}
	return r.runTransaction(ctx, func(sc mongo.SessionContext) error {
		_, err := collection.UpdateOne(sc,
			bson.M{"_id": banca},
			bson.M{"$set": bson.M{
				"rut":          gymnastRut,
				"championship": championship,
				"category":     category,
				"banca":        banca,
				"updated_at":   time.Now().UTC().Format(time.RFC3339Nano),
			}},
			options.Update().SetUpsert(true))
		if err != nil {
			return err
		}
		return messaging.InsertOutbox(sc, r.scoringDB, event)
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
		return collection.FindOne(ctx, bson.M{"_id": banca}).Decode(&doc)
	})
	if err != nil {
		return nil, err
	}
	return &doc, nil
}

// SetPublicGymnast marks a gymnast as public.
func (r *Repository) SetPublicGymnast(ctx context.Context, championship, category, gymnastRut string) (string, error) {
	return r.setGymnastVisibility(ctx, championship, category, gymnastRut, true)
}

// SetPrivateGymnast marks a gymnast as private.
func (r *Repository) SetPrivateGymnast(ctx context.Context, championship, category, gymnastRut string) (string, error) {
	return r.setGymnastVisibility(ctx, championship, category, gymnastRut, false)
}

// SetPublicAllGymnasts marks all gymnasts in a championship as public.
func (r *Repository) SetPublicAllGymnasts(ctx context.Context, championship string) (int32, error) {
	categories, err := r.client.Database(championship).ListCollectionNames(ctx, bson.M{})
	if err != nil {
		return 0, err
	}
	var affected int32
	for _, category := range categories {
		docs, err := r.GetAllGymnasts(ctx, championship, category)
		if err != nil {
			return affected, err
		}
		for _, doc := range docs {
			if _, err := r.setGymnastVisibility(ctx, championship, category, doc.GymnastRut, true); err != nil {
				return affected, err
			}
			affected++
		}
	}
	return affected, nil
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

func (r *Repository) setGymnastVisibility(
	ctx context.Context,
	championship string,
	category string,
	gymnastRut string,
	isPublic bool,
) (string, error) {
	now := time.Now().UTC().Format(time.RFC3339Nano)
	aggregateID := championship + ":" + category + ":" + gymnastRut
	event, err := messaging.NewOutboxEvent(
		ctx,
		"scoring-service",
		messaging.ScoringTopic,
		aggregateID,
		"gimnasia.scoring.result-visibility-changed",
		"scorecard",
		aggregateID,
		&events.ResultVisibilityChanged{
			ChampionshipId: championship,
			Category:       category,
			GymnastRut:     gymnastRut,
			IsPublic:       isPublic,
			UpdatedAt:      now,
		},
	)
	if err != nil {
		return "", err
	}
	err = r.runTransaction(ctx, func(sc mongo.SessionContext) error {
		_, err := r.scoringDB.Collection("public_gymnasts").UpdateOne(
			sc,
			bson.M{"championship": championship, "category": category, "rut": gymnastRut},
			bson.M{"$set": bson.M{
				"championship": championship,
				"category":     category,
				"rut":          gymnastRut,
				"is_public":    isPublic,
				"updated_at":   now,
			}},
			options.Update().SetUpsert(true),
		)
		if err != nil {
			return err
		}
		return messaging.InsertOutbox(sc, r.scoringDB, event)
	})
	return now, err
}

func (r *Repository) runTransaction(ctx context.Context, operation func(mongo.SessionContext) error) error {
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
