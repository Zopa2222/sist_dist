package messaging

import (
	"context"
	"fmt"
	"time"

	"roster-service/internal/events"

	"github.com/google/uuid"
	"go.mongodb.org/mongo-driver/bson"
	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"
	"google.golang.org/grpc/metadata"
	"google.golang.org/protobuf/proto"
)

const RosterTopic = "gimnasia.roster.events.v1"

type OutboxEvent struct {
	EventID     string     `bson:"event_id"`
	Topic       string     `bson:"topic"`
	Key         string     `bson:"key"`
	EventType   string     `bson:"event_type"`
	Value       []byte     `bson:"value"`
	CreatedAt   time.Time  `bson:"created_at"`
	PublishedAt *time.Time `bson:"published_at,omitempty"`
	Attempts    int        `bson:"attempts"`
	LastError   string     `bson:"last_error,omitempty"`
}

func NewOutboxEvent(
	ctx context.Context,
	producer string,
	topic string,
	key string,
	eventType string,
	aggregateType string,
	aggregateID string,
	payload proto.Message,
) (OutboxEvent, error) {
	payloadBytes, err := proto.Marshal(payload)
	if err != nil {
		return OutboxEvent{}, fmt.Errorf("marshal event payload: %w", err)
	}

	eventID := uuid.NewString()
	correlationID, traceparent := metadataValues(ctx)
	if correlationID == "" {
		correlationID = eventID
	}
	envelope := &events.EventEnvelope{
		EventId:       eventID,
		EventType:     eventType,
		SchemaVersion: 1,
		OccurredAt:    time.Now().UTC().Format(time.RFC3339Nano),
		Producer:      producer,
		AggregateType: aggregateType,
		AggregateId:   aggregateID,
		CorrelationId: correlationID,
		Traceparent:   traceparent,
		Payload:       payloadBytes,
	}
	value, err := proto.Marshal(envelope)
	if err != nil {
		return OutboxEvent{}, fmt.Errorf("marshal event envelope: %w", err)
	}

	return OutboxEvent{
		EventID:   eventID,
		Topic:     topic,
		Key:       key,
		EventType: eventType,
		Value:     value,
		CreatedAt: time.Now().UTC(),
	}, nil
}

func InsertOutbox(ctx context.Context, db *mongo.Database, event OutboxEvent) error {
	_, err := db.Collection("outbox_events").InsertOne(ctx, event)
	return err
}

func EnsureOutboxIndexes(ctx context.Context, db *mongo.Database) error {
	_, err := db.Collection("outbox_events").Indexes().CreateMany(ctx, []mongo.IndexModel{
		{Keys: bson.D{{Key: "event_id", Value: 1}}, Options: uniqueIndex()},
		{Keys: bson.D{{Key: "published_at", Value: 1}, {Key: "created_at", Value: 1}}},
		{
			Keys:    bson.D{{Key: "published_at", Value: 1}},
			Options: options.Index().SetExpireAfterSeconds(7 * 24 * 60 * 60),
		},
	})
	return err
}

func metadataValues(ctx context.Context) (string, string) {
	md, ok := metadata.FromIncomingContext(ctx)
	if !ok {
		return "", ""
	}
	var correlationID, traceparent string
	if values := md.Get("x-request-id"); len(values) > 0 {
		correlationID = values[0]
	}
	if values := md.Get("traceparent"); len(values) > 0 {
		traceparent = values[0]
	}
	return correlationID, traceparent
}

func uniqueIndex() *options.IndexOptions {
	return options.Index().SetUnique(true)
}
