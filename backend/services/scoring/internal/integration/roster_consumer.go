package integration

import (
	"context"
	"fmt"
	"log"
	"time"

	"scoring-service/internal/events"

	"github.com/twmb/franz-go/pkg/kgo"
	"go.mongodb.org/mongo-driver/bson"
	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"
	"google.golang.org/protobuf/proto"
)

const (
	rosterTopic        = "gimnasia.roster.events.v1"
	rosterConsumerName = "scoring-roster-projector-v1"
)

type RosterConsumer struct {
	kafka     *kgo.Client
	mongo     *mongo.Client
	scoringDB *mongo.Database
}

func NewRosterConsumer(mongoClient *mongo.Client, scoringDB *mongo.Database, brokers []string) (*RosterConsumer, error) {
	client, err := kgo.NewClient(
		kgo.SeedBrokers(brokers...),
		kgo.ClientID("scoring-roster-consumer"),
		kgo.ConsumerGroup(rosterConsumerName),
		kgo.ConsumeTopics(rosterTopic),
		kgo.DisableAutoCommit(),
	)
	if err != nil {
		return nil, err
	}
	return &RosterConsumer{kafka: client, mongo: mongoClient, scoringDB: scoringDB}, nil
}

func (c *RosterConsumer) EnsureIndexes(ctx context.Context) error {
	_, err := c.scoringDB.Collection("processed_events").Indexes().CreateOne(
		ctx,
		mongo.IndexModel{
			Keys:    bson.D{{Key: "consumer", Value: 1}, {Key: "event_id", Value: 1}},
			Options: options.Index().SetUnique(true),
		},
	)
	return err
}

func (c *RosterConsumer) Run(ctx context.Context) {
	defer c.kafka.Close()
	for {
		fetches := c.kafka.PollFetches(ctx)
		if ctx.Err() != nil {
			return
		}
		if errs := fetches.Errors(); len(errs) > 0 {
			for _, err := range errs {
				log.Printf("[KAFKA] roster fetch error topic=%s partition=%d: %v", err.Topic, err.Partition, err.Err)
			}
			continue
		}
		fetches.EachRecord(func(record *kgo.Record) {
			started := time.Now()
			status := "ok"
			if err := c.processWithRetry(ctx, record); err != nil {
				status = "error"
				log.Printf("[KAFKA] roster event sent to DLQ offset=%d: %v", record.Offset, err)
				if dlqErr := c.sendDLQ(ctx, record, err); dlqErr != nil {
					log.Printf("[KAFKA] unable to write roster DLQ: %v", dlqErr)
					return
				}
				kafkaDLQRecords.WithLabelValues(record.Topic).Inc()
			}
			kafkaConsumerRecords.WithLabelValues(record.Topic, status).Inc()
			kafkaConsumerProcessing.WithLabelValues(record.Topic).Observe(time.Since(started).Seconds())
			if err := c.kafka.CommitRecords(ctx, record); err != nil {
				log.Printf("[KAFKA] roster offset commit failed: %v", err)
			}
		})
	}
}

func (c *RosterConsumer) processWithRetry(ctx context.Context, record *kgo.Record) error {
	var lastErr error
	for attempt := 0; attempt < 3; attempt++ {
		if err := c.process(ctx, record); err != nil {
			lastErr = err
			select {
			case <-ctx.Done():
				return ctx.Err()
			case <-time.After(time.Duration(1<<attempt) * 100 * time.Millisecond):
			}
			continue
		}
		return nil
	}
	return lastErr
}

func (c *RosterConsumer) process(ctx context.Context, record *kgo.Record) error {
	var envelope events.EventEnvelope
	if err := proto.Unmarshal(record.Value, &envelope); err != nil {
		return fmt.Errorf("decode envelope: %w", err)
	}
	if envelope.EventId == "" {
		return fmt.Errorf("event_id is required")
	}

	var gymnast *events.GymnastUpserted
	if envelope.EventType == "gimnasia.roster.gymnast-upserted" {
		gymnast = &events.GymnastUpserted{}
		if err := proto.Unmarshal(envelope.Payload, gymnast); err != nil {
			return fmt.Errorf("decode gymnast payload: %w", err)
		}
		if _, err := c.mongo.Database(gymnast.ChampionshipId).Collection(gymnast.Category).Indexes().CreateOne(
			ctx,
			mongo.IndexModel{
				Keys:    bson.D{{Key: "gymnast_rut", Value: 1}},
				Options: options.Index().SetUnique(true),
			},
		); err != nil {
			return err
		}
	}

	session, err := c.mongo.StartSession()
	if err != nil {
		return err
	}
	defer session.EndSession(ctx)

	_, err = session.WithTransaction(ctx, func(sc mongo.SessionContext) (interface{}, error) {
		inbox := c.scoringDB.Collection("processed_events")
		err := inbox.FindOne(sc, bson.M{"consumer": rosterConsumerName, "event_id": envelope.EventId}).Err()
		if err == nil {
			return nil, nil
		}
		if err != mongo.ErrNoDocuments {
			return nil, err
		}
		err = nil

		switch envelope.EventType {
		case "gimnasia.roster.championship-created":
			var payload events.ChampionshipCreated
			if err := proto.Unmarshal(envelope.Payload, &payload); err != nil {
				return nil, err
			}
			_, err = c.scoringDB.Collection("championships").UpdateOne(
				sc,
				bson.M{"championship_id": payload.ChampionshipId},
				bson.M{"$set": bson.M{"name": payload.Name, "date": payload.Date}},
				options.Update().SetUpsert(true),
			)
		case "gimnasia.roster.gymnast-upserted":
			_, err = c.mongo.Database(gymnast.ChampionshipId).Collection(gymnast.Category).UpdateOne(
				sc,
				bson.M{"gymnast_rut": gymnast.GymnastRut},
				bson.M{"$setOnInsert": bson.M{
					"gymnast_rut": gymnast.GymnastRut,
					"a":           bson.A{},
					"e":           bson.A{},
					"is_public":   false,
				}},
				options.Update().SetUpsert(true),
			)
		case "gimnasia.roster.gymnast-removed":
			var payload events.GymnastRemoved
			if err := proto.Unmarshal(envelope.Payload, &payload); err != nil {
				return nil, err
			}
			collections, listErr := c.mongo.Database(payload.ChampionshipId).ListCollectionNames(sc, bson.M{})
			if listErr != nil {
				return nil, listErr
			}
			for _, collection := range collections {
				if _, err = c.mongo.Database(payload.ChampionshipId).Collection(collection).
					DeleteOne(sc, bson.M{"gymnast_rut": payload.GymnastRut}); err != nil {
					return nil, err
				}
			}
		case "gimnasia.roster.roster-import-completed":
			var payload events.RosterImportCompleted
			if err := proto.Unmarshal(envelope.Payload, &payload); err != nil {
				return nil, err
			}
			_, err = c.scoringDB.Collection("roster_imports").UpdateOne(
				sc,
				bson.M{"import_id": payload.ImportId},
				bson.M{"$set": bson.M{
					"championship_id": payload.ChampionshipId,
					"imported":        payload.Imported,
					"ready":           true,
					"completed_at":    time.Now().UTC(),
				}},
				options.Update().SetUpsert(true),
			)
		case "gimnasia.roster.judge-assignment-changed",
			"gimnasia.roster.judge-assignment-removed":
			// Scoring validates judges synchronously through Roster. The event is
			// acknowledged so future replay remains monotonic.
		default:
			return nil, fmt.Errorf("unsupported event type %q", envelope.EventType)
		}
		if err != nil {
			return nil, err
		}
		_, err = inbox.InsertOne(sc, bson.M{
			"consumer":     rosterConsumerName,
			"event_id":     envelope.EventId,
			"event_type":   envelope.EventType,
			"processed_at": time.Now().UTC(),
		})
		if mongo.IsDuplicateKeyError(err) {
			return nil, nil
		}
		return nil, err
	})
	return err
}

func (c *RosterConsumer) sendDLQ(ctx context.Context, original *kgo.Record, processingErr error) error {
	headers := append([]kgo.RecordHeader{}, original.Headers...)
	headers = append(headers,
		kgo.RecordHeader{Key: "source_topic", Value: []byte(original.Topic)},
		kgo.RecordHeader{Key: "source_partition", Value: []byte(fmt.Sprint(original.Partition))},
		kgo.RecordHeader{Key: "source_offset", Value: []byte(fmt.Sprint(original.Offset))},
		kgo.RecordHeader{Key: "error", Value: []byte(processingErr.Error())},
	)
	return c.kafka.ProduceSync(ctx, &kgo.Record{
		Topic: rosterTopic + ".dlq",
		Key:   original.Key, Value: original.Value, Headers: headers,
	}).FirstErr()
}
