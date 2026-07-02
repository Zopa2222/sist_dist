package messaging

import (
	"context"
	"testing"

	"roster-service/internal/events"

	"google.golang.org/protobuf/proto"
)

func TestNewOutboxEventRoundTrip(t *testing.T) {
	payload := &events.GymnastUpserted{
		ChampionshipId: "championship",
		Category:       "senior",
		GymnastRut:     "11-1",
		GymnastName:    "Test",
		Club:           "Club",
		Order:          1,
	}
	event, err := NewOutboxEvent(
		context.Background(),
		"roster-service",
		RosterTopic,
		"championship",
		"gimnasia.roster.gymnast-upserted",
		"gymnast",
		"championship:senior:11-1",
		payload,
	)
	if err != nil {
		t.Fatal(err)
	}

	var envelope events.EventEnvelope
	if err := proto.Unmarshal(event.Value, &envelope); err != nil {
		t.Fatal(err)
	}
	if envelope.EventId == "" || envelope.SchemaVersion != 1 {
		t.Fatalf("invalid envelope: %+v", &envelope)
	}

	var decoded events.GymnastUpserted
	if err := proto.Unmarshal(envelope.Payload, &decoded); err != nil {
		t.Fatal(err)
	}
	if decoded.GymnastRut != payload.GymnastRut || decoded.Category != payload.Category {
		t.Fatalf("decoded payload=%+v, want %+v", &decoded, payload)
	}
}
