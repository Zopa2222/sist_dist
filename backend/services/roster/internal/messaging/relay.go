package messaging

import (
	"context"
	"log"
	"time"

	"github.com/twmb/franz-go/pkg/kgo"
	"go.mongodb.org/mongo-driver/bson"
	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"
)

type Relay struct {
	collection *mongo.Collection
	client     *kgo.Client
	interval   time.Duration
	batchSize  int64
}

func NewRelay(db *mongo.Database, brokers []string, clientID string, interval time.Duration, batchSize int64) (*Relay, error) {
	client, err := kgo.NewClient(
		kgo.SeedBrokers(brokers...),
		kgo.ClientID(clientID),
		kgo.RequiredAcks(kgo.AllISRAcks()),
		kgo.ProducerBatchCompression(kgo.ZstdCompression()),
	)
	if err != nil {
		return nil, err
	}
	return &Relay{
		collection: db.Collection("outbox_events"),
		client:     client,
		interval:   interval,
		batchSize:  batchSize,
	}, nil
}

func (r *Relay) Run(ctx context.Context) {
	ticker := time.NewTicker(r.interval)
	defer ticker.Stop()
	defer r.client.Close()

	for {
		if err := r.publishBatch(ctx); err != nil && ctx.Err() == nil {
			log.Printf("[KAFKA] outbox relay error: %v", err)
		}
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
		}
	}
}

func (r *Relay) publishBatch(ctx context.Context) error {
	pending, err := r.collection.CountDocuments(ctx, bson.M{"published_at": bson.M{"$exists": false}})
	if err == nil {
		outboxPending.Set(float64(pending))
	}
	var oldest OutboxEvent
	if err := r.collection.FindOne(
		ctx,
		bson.M{"published_at": bson.M{"$exists": false}},
		options.FindOne().SetSort(bson.D{{Key: "created_at", Value: 1}}),
	).Decode(&oldest); err == nil {
		outboxOldestAge.Set(time.Since(oldest.CreatedAt).Seconds())
	} else if err == mongo.ErrNoDocuments {
		outboxOldestAge.Set(0)
	}

	cursor, err := r.collection.Find(
		ctx,
		bson.M{"published_at": bson.M{"$exists": false}},
		options.Find().SetSort(bson.D{{Key: "created_at", Value: 1}}).SetLimit(r.batchSize),
	)
	if err != nil {
		return err
	}
	defer cursor.Close(ctx)

	for cursor.Next(ctx) {
		var event OutboxEvent
		if err := cursor.Decode(&event); err != nil {
			return err
		}
		record := &kgo.Record{
			Topic: event.Topic,
			Key:   []byte(event.Key),
			Value: event.Value,
			Headers: []kgo.RecordHeader{
				{Key: "event_id", Value: []byte(event.EventID)},
				{Key: "event_type", Value: []byte(event.EventType)},
			},
		}
		if err := r.client.ProduceSync(ctx, record).FirstErr(); err != nil {
			kafkaProducerRecords.WithLabelValues(event.Topic, "error").Inc()
			outboxPublishFailures.Inc()
			_, _ = r.collection.UpdateOne(ctx, bson.M{"event_id": event.EventID}, bson.M{
				"$inc": bson.M{"attempts": 1},
				"$set": bson.M{"last_error": err.Error()},
			})
			return err
		}
		kafkaProducerRecords.WithLabelValues(event.Topic, "ok").Inc()
		now := time.Now().UTC()
		if _, err := r.collection.UpdateOne(ctx, bson.M{"event_id": event.EventID}, bson.M{
			"$set": bson.M{"published_at": now, "last_error": ""},
			"$inc": bson.M{"attempts": 1},
		}); err != nil {
			return err
		}
	}
	return cursor.Err()
}
