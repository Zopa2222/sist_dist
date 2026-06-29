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

	pb "roster-service/pb"
	"roster-service/internal/handler"
	"roster-service/internal/repository"
	"roster-service/internal/service"

	"github.com/joho/godotenv"
	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"
	"google.golang.org/grpc"
	"google.golang.org/grpc/health/grpc_health_v1"
	"google.golang.org/grpc/keepalive"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/reflection"
)

const (
	ServiceName = "roster-service"
	Version     = "1.0.0"
)

type contextKey string

func main() {
	// 1. Cargar configuración
	if err := godotenv.Load(); err != nil {
		log.Println("No .env file found, using environment variables")
	}

	port := getEnv("PORT", "50051")
	dbHost := getEnv("DB_HOST", "localhost")
	dbPort := getEnv("DB_PORT", "27017")
	dbName := getEnv("DB_NAME", "roster_db")

	mongoURI := fmt.Sprintf("mongodb://%s:%s", dbHost, dbPort)

	// 2. Inicializar conexión a base de datos
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	client, err := mongo.Connect(ctx, options.Client().ApplyURI(mongoURI))
	if err != nil {
		log.Fatalf("Error conectando a MongoDB: %v", err)
	}
	defer client.Disconnect(context.Background())

	if err := client.Ping(ctx, nil); err != nil {
		log.Fatalf("Error al hacer ping a MongoDB: %v", err)
	}

	log.Println("Conectado a MongoDB")

	// 3. Inicializar Capas (Inyección de Dependencias)
	repo := repository.NewMongoRepository(client, client.Database(dbName))
	svc := service.NewRosterService(repo)
	hdl := handler.NewRosterHandler(svc)

	// 4. Iniciar Servidor gRPC
	lis, err := net.Listen("tcp", ":"+port)
	if err != nil {
		log.Fatalf("Error al escuchar en puerto %s: %v", port, err)
	}

	grpcServer := grpc.NewServer(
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

	// Registro de servicios
	pb.RegisterRosterServiceServer(grpcServer, hdl)
	grpc_health_v1.RegisterHealthServer(grpcServer, hdl) 
	reflection.Register(grpcServer)

	log.Printf("%s v%s escuchando en :%s", ServiceName, Version, port)

	// 5. Manejo de apagado gradual (Graceful Shutdown)
	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)

	go func() {
		<-sigCh
		log.Println("Apagando servidor gRPC...")
		grpcServer.GracefulStop()
	}()

	if err := grpcServer.Serve(lis); err != nil {
		log.Fatalf("Error al servir gRPC: %v", err)
	}
}

func getEnv(key, fallback string) string {
	if value, ok := os.LookupEnv(key); ok {
		return value
	}
	return fallback
}
