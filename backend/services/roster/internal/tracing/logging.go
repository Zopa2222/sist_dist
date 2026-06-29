package tracing

import (
	"context"
	"log/slog"
	"os"
	"path"
	"time"

	"go.opentelemetry.io/otel/trace"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/status"
)

var jsonLogger = slog.New(slog.NewJSONHandler(os.Stdout, nil))

// UnaryServerLoggingInterceptor emite un evento JSON correlacionable por trace_id.
func UnaryServerLoggingInterceptor(serviceName string) grpc.UnaryServerInterceptor {
	return func(
		ctx context.Context,
		req interface{},
		info *grpc.UnaryServerInfo,
		handler grpc.UnaryHandler,
	) (interface{}, error) {
		start := time.Now()
		resp, err := handler(ctx, req)
		code := status.Code(err)
		outcome := "ok"
		level := slog.LevelInfo
		if code != codes.OK {
			outcome = "error"
			level = slog.LevelError
		}

		jsonLogger.LogAttrs(
			ctx,
			level,
			"grpc_request_completed",
			slog.String("service", serviceName),
			slog.String("method", path.Base(info.FullMethod)),
			slog.String("status", outcome),
			slog.String("grpc_code", code.String()),
			slog.Float64("duration_seconds", time.Since(start).Seconds()),
			slog.String("trace_id", traceIDFromContext(ctx)),
			slog.String("request_id", requestIDFromContext(ctx)),
		)
		return resp, err
	}
}

func traceIDFromContext(ctx context.Context) string {
	spanContext := trace.SpanContextFromContext(ctx)
	if !spanContext.IsValid() {
		return ""
	}
	return spanContext.TraceID().String()
}

func requestIDFromContext(ctx context.Context) string {
	if md, ok := metadata.FromIncomingContext(ctx); ok {
		if ids := md.Get("x-request-id"); len(ids) > 0 {
			return ids[0]
		}
	}
	return ""
}
