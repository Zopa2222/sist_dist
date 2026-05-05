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

	"github.com/joho/godotenv"

	"go.mongodb.org/mongo-driver/bson"
	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"

	"google.golang.org/grpc"
	"google.golang.org/grpc/health/grpc_health_v1"
	"google.golang.org/grpc/reflection"
)

const (
	ServiceName = "roster-service"
	Version     = "1.0.0"
)

// ============================================
// SERVER
// ============================================

type server struct {
	pb.UnimplementedRosterServiceServer
	grpc_health_v1.UnimplementedHealthServer

	client *mongo.Client
	db     *mongo.Database
}

// ============================================
// HEALTH CHECK
// ============================================

func (s *server) HealthCheck(
	ctx context.Context,
	req *grpc_health_v1.HealthCheckRequest,
) (*grpc_health_v1.HealthCheckResponse, error) {

	return &grpc_health_v1.HealthCheckResponse{
		Status: grpc_health_v1.HealthCheckResponse_SERVING,
	}, nil
}

func (s *server) Watch(
	req *grpc_health_v1.HealthCheckRequest,
	stream grpc_health_v1.Health_WatchServer,
) error {
	return nil
}

// ============================================
// CAMPEONATOS
// ============================================

func (s *server) CreateChampionship(
	ctx context.Context,
	req *pb.CreateChampionshipRequest,
) (*pb.CreateChampionshipResponse, error) {

	log.Printf("CreateChampionship: %s", req.Name)

	collection := s.db.Collection("championships")

	doc := bson.M{
		"name":       req.Name,
		"created_at": time.Now(),
		"active":     true,
	}

	result, err := collection.InsertOne(ctx, doc)
	if err != nil {
		return nil, err
	}

	return &pb.CreateChampionshipResponse{
		ChampionshipId: fmt.Sprintf("%v", result.InsertedID),
	}, nil
}

func (s *server) GetActiveChampionship(
	ctx context.Context,
	req *pb.GetActiveChampionshipRequest,
) (*pb.GetActiveChampionshipResponse, error) {

	collection := s.db.Collection("championships")

	var championship bson.M

	err := collection.FindOne(ctx, bson.M{
		"active": true,
	}).Decode(&championship)

	if err != nil {
		return nil, err
	}

	name, _ := championship["name"].(string)

	return &pb.GetActiveChampionshipResponse{
		ChampionshipId: fmt.Sprintf("%v", championship["_id"]),
		Name:           name,
		Date:           time.Now().Format("2006-01-02"),
		Categories:     []string{},
	}, nil
}

// ============================================
// GYMNASTS
// ============================================

func (s *server) CreateGymnast(
	ctx context.Context,
	req *pb.CreateGymnastRequest,
) (*pb.CreateGymnastResponse, error) {

	log.Printf("CreateGymnast: %s", req.GymnastRut)

	collection := s.db.Collection("gymnasts")

	doc := bson.M{
		"gymnast_rut":     req.GymnastRut,
		"name":            req.Name,
		"club":            req.Club,
		"category":        req.Category,
		"order":           req.Order,
		"championship_id": req.ChampionshipId,
		"created_at":      time.Now(),
	}

	_, err := collection.InsertOne(ctx, doc)
	if err != nil {
		return nil, err
	}

	return &pb.CreateGymnastResponse{
		GymnastRut: req.GymnastRut,
	}, nil
}

func (s *server) UpdateGymnast(
	ctx context.Context,
	req *pb.UpdateGymnastRequest,
) (*pb.UpdateGymnastResponse, error) {

	log.Printf("UpdateGymnast: %s", req.GymnastRut)

	collection := s.db.Collection("gymnasts")

	filter := bson.M{
		"gymnast_rut":     req.GymnastRut,
		"championship_id": req.ChampionshipId,
	}

	update := bson.M{
		"$set": bson.M{
			"name":     req.Name,
			"club":     req.Club,
			"category": req.Category,
			"order":    req.Order,
		},
	}

	_, err := collection.UpdateOne(ctx, filter, update)
	if err != nil {
		return nil, err
	}

	return &pb.UpdateGymnastResponse{
		Ok: true,
	}, nil
}

func (s *server) DeleteGymnast(
	ctx context.Context,
	req *pb.DeleteGymnastRequest,
) (*pb.DeleteGymnastResponse, error) {

	log.Printf("DeleteGymnast: %s", req.GymnastRut)

	collection := s.db.Collection("gymnasts")

	filter := bson.M{
		"gymnast_rut":     req.GymnastRut,
		"championship_id": req.ChampionshipId,
	}

	_, err := collection.DeleteOne(ctx, filter)
	if err != nil {
		return nil, err
	}

	return &pb.DeleteGymnastResponse{
		Ok: true,
	}, nil
}

func (s *server) GetGymnastsByCategory(
	ctx context.Context,
	req *pb.GetGymnastsByCategoryRequest,
) (*pb.GetGymnastsByCategoryResponse, error) {

	log.Printf("GetGymnastsByCategory: %s", req.Category)

	collection := s.db.Collection("gymnasts")

	filter := bson.M{
		"championship_id": req.ChampionshipId,
		"category":        req.Category,
	}

	cursor, err := collection.Find(ctx, filter)
	if err != nil {
		return nil, err
	}
	defer cursor.Close(ctx)

	var gymnasts []*pb.Gymnast

	for cursor.Next(ctx) {
		var doc bson.M

		if err := cursor.Decode(&doc); err != nil {
			continue
		}

		gymnast := &pb.Gymnast{
			GymnastRut: getString(doc, "gymnast_rut"),
			Name:       getString(doc, "name"),
			Club:       getString(doc, "club"),
			Order:      getInt32(doc, "order"),
		}

		gymnasts = append(gymnasts, gymnast)
	}

	return &pb.GetGymnastsByCategoryResponse{
		Gymnasts: gymnasts,
	}, nil
}

// ============================================
// JUDGES
// ============================================

func (s *server) CreateJudge(
	ctx context.Context,
	req *pb.CreateJudgeRequest,
) (*pb.CreateJudgeResponse, error) {

	log.Printf("CreateJudge: %s", req.Rut)

	collection := s.db.Collection("judges")

	doc := bson.M{
		"rut":              req.Rut,
		"name":             req.Name,
		"role":             req.Role,
		"banca":            req.Banca,
		"championship_id":  req.ChampionshipId,
		"created_at":       time.Now(),
	}

	_, err := collection.InsertOne(ctx, doc)
	if err != nil {
		return nil, err
	}

	return &pb.CreateJudgeResponse{
		JudgeRut: req.Rut,
	}, nil
}

func (s *server) UpdateJudge(
	ctx context.Context,
	req *pb.UpdateJudgeRequest,
) (*pb.UpdateJudgeResponse, error) {

	collection := s.db.Collection("judges")

	filter := bson.M{
		"rut":              req.JudgeRut,
		"championship_id":  req.ChampionshipId,
	}

	update := bson.M{
		"$set": bson.M{
			"role":  req.Role,
			"banca": req.Banca,
		},
	}

	_, err := collection.UpdateOne(ctx, filter, update)
	if err != nil {
		return nil, err
	}

	return &pb.UpdateJudgeResponse{
		Ok: true,
	}, nil
}

func (s *server) DeleteJudge(
	ctx context.Context,
	req *pb.DeleteJudgeRequest,
) (*pb.DeleteJudgeResponse, error) {

	collection := s.db.Collection("judges")

	filter := bson.M{
		"rut":              req.JudgeRut,
		"championship_id":  req.ChampionshipId,
	}

	_, err := collection.DeleteOne(ctx, filter)
	if err != nil {
		return nil, err
	}

	return &pb.DeleteJudgeResponse{
		Ok: true,
	}, nil
}

func (s *server) GetJudgeRoleByRut(
	ctx context.Context,
	req *pb.GetJudgeRoleByRutRequest,
) (*pb.GetJudgeRoleByRutResponse, error) {

	collection := s.db.Collection("judges")

	filter := bson.M{
		"rut":              req.JudgeRut,
		"championship_id":  req.ChampionshipId,
	}

	var judge bson.M

	err := collection.FindOne(ctx, filter).Decode(&judge)
	if err != nil {
		return nil, err
	}

	return &pb.GetJudgeRoleByRutResponse{
		Role:  getString(judge, "role"),
		Banca: getInt32(judge, "banca"),
	}, nil
}

func (s *server) GetJudgeBanca(
	ctx context.Context,
	req *pb.GetJudgeBancaRequest,
) (*pb.GetJudgeBancaResponse, error) {

	collection := s.db.Collection("judges")

	filter := bson.M{
		"rut":              req.JudgeRut,
		"championship_id":  req.ChampionshipId,
	}

	var judge bson.M

	err := collection.FindOne(ctx, filter).Decode(&judge)
	if err != nil {
		return nil, err
	}

	return &pb.GetJudgeBancaResponse{
		Banca: getInt32(judge, "banca"),
	}, nil
}

func (s *server) GetJudgesByChampionship(
	ctx context.Context,
	req *pb.GetJudgesByChampionshipRequest,
) (*pb.GetJudgesByChampionshipResponse, error) {

	collection := s.db.Collection("judges")

	cursor, err := collection.Find(ctx, bson.M{
		"championship_id": req.ChampionshipId,
	})

	if err != nil {
		return nil, err
	}

	defer cursor.Close(ctx)

	var judges []*pb.Judge

	for cursor.Next(ctx) {
		var doc bson.M

		if err := cursor.Decode(&doc); err != nil {
			continue
		}

		judges = append(judges, &pb.Judge{
			Rut:    getString(doc, "rut"),
			Name:   getString(doc, "name"),
			Role:   getString(doc, "role"),
			Banca:  getInt32(doc, "banca"),
		})
	}

	return &pb.GetJudgesByChampionshipResponse{
		Judges: judges,
	}, nil
}

// ============================================
// CATEGORIES
// ============================================

func (s *server) GetCategoriesByChampionship(
	ctx context.Context,
	req *pb.GetCategoriesByChampionshipRequest,
) (*pb.GetCategoriesByChampionshipResponse, error) {

	collection := s.db.Collection("gymnasts")

	cursor, err := collection.Distinct(ctx, "category", bson.M{
		"championship_id": req.ChampionshipId,
	})

	if err != nil {
		return nil, err
	}

	var categories []string

	for _, c := range cursor {
		if str, ok := c.(string); ok {
			categories = append(categories, str)
		}
	}

	return &pb.GetCategoriesByChampionshipResponse{
		Categories: categories,
	}, nil
}

// ============================================
// HELPERS
// ============================================

func getString(doc bson.M, key string) string {
	val, ok := doc[key].(string)
	if !ok {
		return ""
	}
	return val
}

func getInt32(doc bson.M, key string) int32 {
	val, ok := doc[key].(int32)
	if ok {
		return val
	}

	intVal, ok := doc[key].(int)
	if ok {
		return int32(intVal)
	}

	return 0
}

// ============================================
// MONGODB
// ============================================

func connectMongo(ctx context.Context, mongoURI string) (*mongo.Client, error) {

	client, err := mongo.Connect(
		ctx,
		options.Client().ApplyURI(mongoURI),
	)

	if err != nil {
		return nil, err
	}

	if err := client.Ping(ctx, nil); err != nil {
		return nil, err
	}

	log.Println("Connected to MongoDB")

	return client, nil
}

// ============================================
// MAIN
// ============================================

func main() {

	err := godotenv.Load()
	if err != nil {
		log.Println("No .env file found")
	}

	port := os.Getenv("PORT")
	if port == "" {
		port = "50051"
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

	mongoURI := fmt.Sprintf(
		"mongodb://%s:%s",
		dbHost,
		dbPort,
	)

	ctx, cancel := context.WithTimeout(
		context.Background(),
		10*time.Second,
	)

	defer cancel()

	client, err := connectMongo(ctx, mongoURI)
	if err != nil {
		log.Fatalf("Mongo error: %v", err)
	}

	defer client.Disconnect(context.Background())

	lis, err := net.Listen("tcp", ":"+port)
	if err != nil {
		log.Fatalf("listen error: %v", err)
	}

	grpcServer := grpc.NewServer()

	srv := &server{
		client: client,
		db:     client.Database(dbName),
	}

	grpc_health_v1.RegisterHealthServer(grpcServer, srv)

	pb.RegisterRosterServiceServer(grpcServer, srv)

	reflection.Register(grpcServer)

	log.Printf(
		"%s v%s running on :%s",
		ServiceName,
		Version,
		port,
	)

	log.Printf(
		"MongoDB connected (%s:%s/%s)",
		dbHost,
		dbPort,
		dbName,
	)

	sigCh := make(chan os.Signal, 1)

	signal.Notify(
		sigCh,
		syscall.SIGINT,
		syscall.SIGTERM,
	)

	go func() {
		<-sigCh

		log.Println("Shutting down gRPC server...")

		grpcServer.GracefulStop()
	}()

	if err := grpcServer.Serve(lis); err != nil {
		log.Fatalf("Serve error: %v", err)
	}
}
