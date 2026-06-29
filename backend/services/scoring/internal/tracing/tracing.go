// Package tracing configura OpenTelemetry para distributed tracing.
//
// Inicializa un TracerProvider con exporter OTLP/HTTP hacia Jaeger y
// registra el propagador W3C TraceContext para continuar los traces que
// llegan desde el gateway. Si OTEL_EXPORTER_OTLP_ENDPOINT no está definido,
// el tracing queda deshabilitado y el servicio funciona igual.
package tracing

import (
	"context"
	"log"
	"os"

	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp"
	"go.opentelemetry.io/otel/propagation"
	"go.opentelemetry.io/otel/sdk/resource"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	semconv "go.opentelemetry.io/otel/semconv/v1.26.0"
)

// Init configura el tracing global y devuelve una función de shutdown.
func Init(ctx context.Context, serviceName string) func() {
	if os.Getenv("OTEL_EXPORTER_OTLP_ENDPOINT") == "" {
		log.Println("OTEL endpoint no definido; tracing deshabilitado")
		return func() {}
	}

	exp, err := otlptracehttp.New(ctx)
	if err != nil {
		log.Printf("otel: error inicializando exporter: %v", err)
		return func() {}
	}

	res, err := resource.New(ctx, resource.WithAttributes(
		semconv.ServiceName(serviceName),
	))
	if err != nil {
		log.Printf("otel: error creando resource: %v", err)
		res = resource.Default()
	}

	tp := sdktrace.NewTracerProvider(
		sdktrace.WithBatcher(exp),
		sdktrace.WithResource(res),
	)
	otel.SetTracerProvider(tp)
	otel.SetTextMapPropagator(propagation.NewCompositeTextMapPropagator(
		propagation.TraceContext{},
		propagation.Baggage{},
	))

	log.Printf("otel: tracing inicializado para %s", serviceName)
	return func() {
		_ = tp.Shutdown(context.Background())
	}
}
