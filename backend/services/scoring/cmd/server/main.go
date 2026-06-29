package main

import (
	"context"
	"fmt"
	"log"
	"net"
	"net/http"
	"time"

	"scoring-service/internal/config"
	"scoring-service/internal/handler"
	"scoring-service/internal/metrics"
	"scoring-service/internal/repository"
	"scoring-service/internal/service"
	"scoring-service/internal/tracing"

	pb "scoring-service/pb"

	"github.com/joho/godotenv"
	"github.com/prometheus/client_golang/prometheus/promhttp"
	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"
	"go.opentelemetry.io/contrib/instrumentation/google.golang.org/grpc/otelgrpc"
	"google.golang.org/grpc"
	"google.golang.org/grpc/health/grpc_health_v1"
	"google.golang.org/grpc/keepalive"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/reflection"
)

type contextKey string

func main() {
	// Load environment variables
	_ = godotenv.Load()

	// Load configuration
	cfg := config.Load()

	// Observabilidad: distributed tracing hacia Jaeger.
	shutdownTracing := tracing.Init(context.Background(), "scoring-service")
	defer shutdownTracing()

	// Connect to MongoDB
	ctx, cancel := context.WithTimeout(context.Background(), time.Duration(cfg.MongoConnectTimeout)*time.Second)
	defer cancel()

	client, err := connectMongo(ctx, cfg.MongoURI())
	if err != nil {
		log.Fatalf("Failed to connect to MongoDB: %v", err)
	}
	defer client.Disconnect(context.Background())

	// Initialize layers
	repo := repository.New(client, cfg)
	svc := service.New(repo)
	h := handler.New(svc)

	// Metrics HTTP server
	go func() {
		mux := http.NewServeMux()
		mux.Handle("/metrics", promhttp.Handler())
		log.Println("Metrics server on :9103")
		if err := http.ListenAndServe(":9103", mux); err != nil {
			log.Printf("Metrics server error: %v", err)
		}
	}()

	// Start gRPC server
	lis, err := net.Listen("tcp", fmt.Sprintf(":%s", cfg.GRPCPort))
	if err != nil {
		log.Fatalf("Failed to listen on port %s: %v", cfg.GRPCPort, err)
	}

	srv := grpc.NewServer(
		grpc.ConnectionTimeout(5*time.Second),
		grpc.KeepaliveParams(keepalive.ServerParameters{
			Time:              30 * time.Second,
			Timeout:           10 * time.Second,
			MaxConnectionIdle: 5 * time.Minute,
		}),
		grpc.KeepaliveEnforcementPolicy(keepalive.EnforcementPolicy{
			MinTime:             10 * time.Second,
			PermitWithoutStream: true,
		}),
		grpc.StatsHandler(otelgrpc.NewServerHandler()),
		grpc.ChainUnaryInterceptor(
			func(ctx context.Context, req interface{}, info *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (interface{}, error) {
				if md, ok := metadata.FromIncomingContext(ctx); ok {
					if ids := md.Get("x-request-id"); len(ids) > 0 {
						ctx = context.WithValue(ctx, contextKey("request_id"), ids[0])
					}
				}
				ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
				defer cancel()
				return handler(ctx, req)
			},
			metrics.UnaryServerInterceptor,
			tracing.UnaryServerLoggingInterceptor("scoring-service"),
		),
	)
	pb.RegisterScoringServiceServer(srv, h)
	grpc_health_v1.RegisterHealthServer(srv, h)
	reflection.Register(srv)

	log.Printf("Scoring service gRPC server running on :%s | MongoDB: %s/%s | Retries: %d | metrics: :9103",
		cfg.GRPCPort, cfg.MongoURI(), cfg.DBName, cfg.MongoMaxRetries)

	if err := srv.Serve(lis); err != nil {
		log.Fatalf("Failed to serve: %v", err)
	}
}

func connectMongo(ctx context.Context, uri string) (*mongo.Client, error) {
	client, err := mongo.Connect(ctx, options.Client().ApplyURI(uri))
	if err != nil {
		return nil, fmt.Errorf("mongo connect: %w", err)
	}
	if err := client.Ping(ctx, nil); err != nil {
		return nil, fmt.Errorf("mongo ping: %w", err)
	}
	log.Println("Connected to MongoDB")
	return client, nil
}
