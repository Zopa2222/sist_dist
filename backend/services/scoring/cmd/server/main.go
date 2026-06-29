package main

import (
	"context"
	"fmt"
	"log"
	"net"
	"time"

	"scoring-service/internal/config"
	"scoring-service/internal/handler"
	"scoring-service/internal/repository"
	"scoring-service/internal/service"

	pb "scoring-service/pb"

	"github.com/joho/godotenv"
	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"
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
		grpc.UnaryInterceptor(func(ctx context.Context, req interface{}, info *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (interface{}, error) {
			// Extract request-id from incoming gRPC metadata
			if md, ok := metadata.FromIncomingContext(ctx); ok {
				if ids := md.Get("x-request-id"); len(ids) > 0 {
					ctx = context.WithValue(ctx, contextKey("request_id"), ids[0])
				}
			}
			ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
			defer cancel()
			return handler(ctx, req)
		}),
	)
	pb.RegisterScoringServiceServer(srv, h)
	grpc_health_v1.RegisterHealthServer(srv, h)
	reflection.Register(srv)

	log.Printf("Scoring service gRPC server running on :%s | MongoDB: %s/%s | Retries: %d",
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
