package main

import (
	"context"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"syscall"
	"time"

	"roster-service/internal/handler"
	"roster-service/internal/messaging"
	"roster-service/internal/metrics"
	"roster-service/internal/repository"
	"roster-service/internal/service"
	"roster-service/internal/tracing"
	pb "roster-service/pb"

	"github.com/joho/godotenv"
	"github.com/prometheus/client_golang/prometheus/promhttp"
	"go.mongodb.org/mongo-driver/bson"
	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"
	"go.opentelemetry.io/contrib/instrumentation/google.golang.org/grpc/otelgrpc"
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
	dbReplicaSet := getEnv("DB_REPLICA_SET", "")

	// Observabilidad: distributed tracing hacia Jaeger.
	shutdownTracing := tracing.Init(context.Background(), ServiceName)
	defer shutdownTracing()

	mongoURI := fmt.Sprintf("mongodb://%s:%s", dbHost, dbPort)
	if dbReplicaSet != "" {
		mongoURI += "/?replicaSet=" + dbReplicaSet
	}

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
	if err := messaging.EnsureOutboxIndexes(ctx, client.Database(dbName)); err != nil {
		log.Fatalf("Error creando índices de outbox: %v", err)
	}
	if _, err := client.Database(dbName).Collection("championships").Indexes().CreateOne(
		ctx,
		mongo.IndexModel{Keys: bson.D{{Key: "name", Value: 1}}, Options: options.Index().SetUnique(true)},
	); err != nil {
		log.Fatalf("Error creando índice de campeonatos: %v", err)
	}
	if _, err := client.Database(dbName).Collection("import_operations").Indexes().CreateOne(
		ctx,
		mongo.IndexModel{Keys: bson.D{{Key: "import_id", Value: 1}}, Options: options.Index().SetUnique(true)},
	); err != nil {
		log.Fatalf("Error creando índice de importaciones: %v", err)
	}

	// 3. Inicializar Capas (Inyección de Dependencias)
	repo := repository.NewMongoRepository(client, client.Database(dbName))
	svc := service.NewRosterService(repo)
	hdl := handler.NewRosterHandler(svc)

	relayCtx, stopRelay := context.WithCancel(context.Background())
	defer stopRelay()
	if strings.EqualFold(getEnv("KAFKA_ENABLED", "false"), "true") {
		intervalMS, _ := strconv.Atoi(getEnv("KAFKA_OUTBOX_POLL_INTERVAL_MS", "500"))
		batchSize, _ := strconv.ParseInt(getEnv("KAFKA_OUTBOX_BATCH_SIZE", "100"), 10, 64)
		relay, err := messaging.NewRelay(
			client.Database(dbName),
			strings.Split(getEnv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092"), ","),
			"roster-service-outbox",
			time.Duration(intervalMS)*time.Millisecond,
			batchSize,
		)
		if err != nil {
			log.Fatalf("Error creando Kafka relay: %v", err)
		}
		go relay.Run(relayCtx)
		log.Println("Kafka outbox relay iniciado")
	}

	// 4. Servidor HTTP para métricas Prometheus
	go func() {
		mux := http.NewServeMux()
		mux.Handle("/metrics", promhttp.Handler())
		log.Println("Metrics server on :9102")
		if err := http.ListenAndServe(":9102", mux); err != nil {
			log.Printf("Metrics server error: %v", err)
		}
	}()

	// 5. Iniciar Servidor gRPC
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
			tracing.UnaryServerLoggingInterceptor(ServiceName),
		),
	)

	// Registro de servicios
	pb.RegisterRosterServiceServer(grpcServer, hdl)
	grpc_health_v1.RegisterHealthServer(grpcServer, hdl)
	reflection.Register(grpcServer)

	log.Printf("%s v%s escuchando en :%s (metrics: :9102)", ServiceName, Version, port)

	// 5. Manejo de apagado gradual (Graceful Shutdown)
	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)

	go func() {
		<-sigCh
		log.Println("Apagando servidor gRPC...")
		stopRelay()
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
