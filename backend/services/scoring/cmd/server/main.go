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
	"google.golang.org/grpc/reflection"
)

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

	srv := grpc.NewServer()
	pb.RegisterScoringServiceServer(srv, h)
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
