package main

import (
	"context"
	"fmt"
	"log"
	"net"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/joho/godotenv"

	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"
	"google.golang.org/grpc"
	"google.golang.org/grpc/health/grpc_health_v1"
	"google.golang.org/grpc/reflection"
)

const (
	ServiceName = "roster-service"
	Version    = "1.0.0"
)

// Server with MongoDB client
type server struct {
	grpc_health_v1.UnimplementedHealthServer
	client *mongo.Client
	db     *mongo.Database
}

// HealthCheck implements the gRPC health check
func (s *server) HealthCheck(ctx context.Context, req *grpc_health_v1.HealthCheckRequest) (*grpc_health_v1.HealthCheckResponse, error) {
	return &grpc_health_v1.HealthCheckResponse{
		Status: grpc_health_v1.HealthCheckResponse_SERVING,
	}, nil
}

// Watch implements the gRPC health watch
func (s *server) Watch(req *grpc_health_v1.HealthCheckRequest, stream grpc_health_v1.Health_WatchServer) error {
	return nil
}

// connectMongo connects to MongoDB
func connectMongo(ctx context.Context, mongoURI string) (*mongo.Client, error) {
	client, err := mongo.Connect(ctx, options.Client().ApplyURI(mongoURI))
	if err != nil {
		return nil, err
	}

	if err := client.Ping(ctx, nil); err != nil {
		return nil, err
	}

	log.Println("Connected to MongoDB")
	return client, nil
}

func main() {
	// Load .env file
	err := godotenv.Load()
	if err != nil {
		log.Println("No .env file found, using system environment variables")
	}

	// Get environment variables with defaults
	port := os.Getenv("PORT")
	if port == "" {
		port = "8002"
	}

	dbHost := os.Getenv("DB_HOST")
	if dbHost == "" {
		dbHost = "localhost"
	}

	dbPort := os.Getenv("DB_PORT")
	if dbPort == "" {
		dbPort = "27017"
	}

	dbName := os.Getenv("DB_NAME")
	if dbName == "" {
		dbName = "roster_db"
	}

	// Build MongoDB URI
	mongoURI := fmt.Sprintf("mongodb://%s:%s", dbHost, dbPort)

	// Connect to MongoDB
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	client, err := connectMongo(ctx, mongoURI)
	if err != nil {
		log.Printf("Error connecting to MongoDB: %v", err)
		// Continue without MongoDB connection - service can still serve health checks
	} else {
		defer client.Disconnect(context.Background())
	}

	// Create listener
	lis, err := net.Listen("tcp", ":"+port)
	if err != nil {
		log.Fatalf("failed to listen: %v", err)
	}

	// Create gRPC server
	s := grpc.NewServer()

	// Register health server
	var srv *server
	if client != nil {
		srv = &server{
			client: client,
			db:     client.Database(dbName),
		}
	} else {
		srv = &server{
			client: client,
		}
	}

	grpc_health_v1.RegisterHealthServer(s, srv)
	reflection.Register(s)

	log.Printf("%s v%s starting on port %s", ServiceName, Version, port)
	if client != nil {
		log.Printf("Connected to MongoDB (%s:%s/%s)", dbHost, dbPort, dbName)
	}

	// Handle shutdown
	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)

	go func() {
		<-sigCh
		log.Println("shutting down...")
		s.GracefulStop()
	}()

	if err := s.Serve(lis); err != nil {
		log.Fatalf("failed to serve: %v", err)
	}

	fmt.Println("Roster service stopped")
}