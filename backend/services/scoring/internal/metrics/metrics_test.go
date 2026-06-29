package metrics

import (
	"context"
	"errors"
	"testing"

	dto "github.com/prometheus/client_model/go"
	"google.golang.org/grpc"
)

func counterValue(t *testing.T, method, status string) float64 {
	t.Helper()
	var metric dto.Metric
	if err := GRPCRequestsTotal.WithLabelValues(method, status).Write(&metric); err != nil {
		t.Fatalf("write counter: %v", err)
	}
	return metric.GetCounter().GetValue()
}

func TestUnaryServerInterceptorRecordsErrorsAndPreservesThem(t *testing.T) {
	const method = "TestScoringFailure"
	before := counterValue(t, method, "error")
	expected := errors.New("handler failed")

	_, err := UnaryServerInterceptor(
		context.Background(),
		nil,
		&grpc.UnaryServerInfo{FullMethod: "/scoring.ScoringService/" + method},
		func(context.Context, interface{}) (interface{}, error) {
			return nil, expected
		},
	)

	if !errors.Is(err, expected) {
		t.Fatalf("expected original error, got %v", err)
	}
	if got := counterValue(t, method, "error"); got != before+1 {
		t.Fatalf("counter delta = %v, want 1", got-before)
	}
}
