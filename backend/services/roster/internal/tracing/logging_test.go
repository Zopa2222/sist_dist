package tracing

import (
	"context"
	"testing"

	oteltrace "go.opentelemetry.io/otel/trace"
)

func TestTraceIDFromContext(t *testing.T) {
	traceID, err := oteltrace.TraceIDFromHex("4bf92f3577b34da6a3ce929d0e0e4736")
	if err != nil {
		t.Fatal(err)
	}
	spanID, err := oteltrace.SpanIDFromHex("00f067aa0ba902b7")
	if err != nil {
		t.Fatal(err)
	}
	spanContext := oteltrace.NewSpanContext(oteltrace.SpanContextConfig{
		TraceID: traceID,
		SpanID:  spanID,
	})
	ctx := oteltrace.ContextWithSpanContext(context.Background(), spanContext)

	if got := traceIDFromContext(ctx); got != traceID.String() {
		t.Fatalf("trace id = %q, want %q", got, traceID.String())
	}
	if got := traceIDFromContext(context.Background()); got != "" {
		t.Fatalf("invalid context trace id = %q, want empty", got)
	}
}
