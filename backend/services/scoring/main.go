package main

import (
	"context"
	"fmt"
	"log"
	"net"
	"os"
	"time"

	pb "scoring-service/pb"

	"github.com/joho/godotenv"

	"go.mongodb.org/mongo-driver/bson"
	"go.mongodb.org/mongo-driver/mongo"
	"go.mongodb.org/mongo-driver/mongo/options"
	"google.golang.org/grpc"
	"google.golang.org/grpc/reflection"
)

type server struct {
	pb.UnimplementedScoringServiceServer
	client *mongo.Client
	db     *mongo.Database
}

// ============================================
// ESTRUCTURAS PARA MONGODB
// ============================================

type Score struct {
	Rut       string    `bson:"rut"`
	Db        *float64  `bson:"db"`
	Da        *float64  `bson:"da"`
	A         []float64 `bson:"a"`
	E         []float64 `bson:"e"`
	Descuento *float64  `bson:"descuento"`
	Total     *float64  `bson:"total"`
}

type GymnastActive struct {
	Rut       string `bson:"rut"`
	UpdatedAt string `bson:"updated_at"`
}

// ============================================
// MÉTODOS DEL SERVIDOR
// ============================================

func (s *server) InitializeChampionship(
	ctx context.Context,
	req *pb.InitializeChampionshipRequest,
) (*pb.InitializeChampionshipResponse, error) {

	log.Printf("InitializeChampionship: %s", req.Championship)

	categoryStatuses := make([]*pb.CategoryStatus, 0)

	// Crear BD con el nombre del campeonato
	championshipDB := s.client.Database(req.Championship)

	// Crear colecciones para cada categoría con las gymnastas
	for _, cat := range req.Categories {
		// Colección con el nombre de la categoría
		collection := championshipDB.Collection(cat.Category)

		// Crear índice único en el subcampo rut
		opts := options.Index().SetUnique(false)
		indexModel := mongo.IndexModel{
			Keys:    bson.D{{Key: "rut", Value: 1}},
			Options: opts,
		}
		indexOpts := options.CreateIndexes().SetMaxTime(10 * time.Second)
		collection.Indexes().CreateOne(ctx, indexModel, indexOpts)

		// Insertar un documento por cada gymnasta
		for _, rut := range cat.GymnastRuts {
			doc := Score{
				Rut: rut,
				Db:  nil,
				Da:  nil,
				A:   []float64{},
				E:   []float64{},
			}

			_, err := collection.InsertOne(ctx, doc)
			if err != nil {
				log.Printf("Error insertando gymnasta %s: %v", rut, err)
			}
		}

		categoryStatuses = append(categoryStatuses, &pb.CategoryStatus{
			Category: cat.Category,
			Inserted: int32(len(cat.GymnastRuts)),
		})
	}

	return &pb.InitializeChampionshipResponse{
		Championship: req.Championship,
		Categories:   categoryStatuses,
	}, nil
}

func (s *server) StoreScore(
	ctx context.Context,
	req *pb.StoreScoreRequest,
) (*pb.StoreScoreResponse, error) {

	log.Printf("StoreScore: %s/%s/%s role=%s value=%v", req.Championship, req.Category, req.GymnastRut, req.Role, req.Value)

	// BD = campeonato, Colección = categoría
	championshipDB := s.client.Database(req.Championship)
	collection := championshipDB.Collection(req.Category)

	// Construir el filtro para encontrar a la gymnasta
	filter := bson.M{"rut": req.GymnastRut}

	// Construir la actualización según el rol del juez
	var updateDoc bson.M
	switch req.Role {
	case "db":
		updateDoc = bson.M{"$set": bson.M{"db": req.Value}}
	case "da":
		updateDoc = bson.M{"$set": bson.M{"da": req.Value}}
	case "a":
		// Agregar el valor al array A usando $push
		updateDoc = bson.M{"$push": bson.M{"a": req.Value}}
	case "e":
		// Agregar el valor al array E usando $push
		updateDoc = bson.M{"$push": bson.M{"e": req.Value}}
	case "desc":
		updateDoc = bson.M{"$set": bson.M{"descuento": req.Value}}
	default:
		return &pb.StoreScoreResponse{Ok: false}, nil
	}

	opts := options.Update().SetUpsert(true)
	_, err := collection.UpdateOne(ctx, filter, updateDoc, opts)
	if err != nil {
		log.Printf("Error almacenando puntuación: %v", err)
		return &pb.StoreScoreResponse{Ok: false}, nil
	}

	// Calcular el total si todos los valores están disponibles
	s.calculateTotal(ctx, req.Championship, req.Category, req.GymnastRut)

	return &pb.StoreScoreResponse{Ok: true}, nil
}

func (s *server) GetFinalResults(
	ctx context.Context,
	req *pb.GetFinalResultsRequest,
) (*pb.GetFinalResultsResponse, error) {

	log.Printf("GetFinalResults: %s/%s", req.Championship, req.Category)

	// BD = campeonato, Colección = categoría
	championshipDB := s.client.Database(req.Championship)
	collection := championshipDB.Collection(req.Category)

	// Buscar todos los documentos de la categoría
	cursor, err := collection.Find(ctx, bson.M{})
	if err != nil {
		log.Printf("Error obteniendo resultados: %v", err)
		return nil, err
	}
	defer cursor.Close(ctx)

	var mongoScores []Score
	if err = cursor.All(ctx, &mongoScores); err != nil {
		log.Printf("Error decodificando resultados: %v", err)
		return nil, err
	}

	// Convertir de estructura Go a protobuf
	var pbScores []*pb.Score
	for _, score := range mongoScores {
		pbScores = append(pbScores, &pb.Score{
			GymnastRut: score.Rut,
			Db:         dbToFloat(score.Db),
			Da:         dbToFloat(score.Da),
			A:          score.A,
			E:          score.E,
			Descuento:  dbToFloat(score.Descuento),
			Total:      dbToFloat(score.Total),
		})
	}

	return &pb.GetFinalResultsResponse{
		Championship: req.Championship,
		Category:     req.Category,
		Scores:       pbScores,
	}, nil
}

func (s *server) GetGymnastDisplay(
	ctx context.Context,
	req *pb.GetGymnastDisplayRequest,
) (*pb.GetGymnastDisplayResponse, error) {

	log.Printf("GetGymnastDisplay: %s/%s", req.Championship, req.Category)

	globalDB := s.client.Database("global_db")
	collection := globalDB.Collection("gimnasta_activa")

	var gymnast GymnastActive
	err := collection.FindOne(ctx, bson.M{}).Decode(&gymnast)
	if err != nil && err != mongo.ErrNoDocuments {
		log.Printf("Error obteniendo gymnasta en pantalla: %v", err)
		return nil, err
	}

	// Obtener el puntaje de la gymnasta activa
	// BD = campeonato, Colección = categoría
	championshipDB := s.client.Database(req.Championship)
	scoringCollection := championshipDB.Collection(req.Category)
	var score Score
	err = scoringCollection.FindOne(ctx, bson.M{"rut": gymnast.Rut}).Decode(&score)
	if err != nil && err != mongo.ErrNoDocuments {
		log.Printf("Error obteniendo puntaje: %v", err)
		return nil, err
	}

	return &pb.GetGymnastDisplayResponse{
		Scores: &pb.Score{
			GymnastRut: score.Rut,
			Db:         dbToFloat(score.Db),
			Da:         dbToFloat(score.Da),
			A:          score.A,
			E:          score.E,
			Descuento:  dbToFloat(score.Descuento),
			Total:      dbToFloat(score.Total),
		},
	}, nil
}

func (s *server) SetGymnastDisplay(
	ctx context.Context,
	req *pb.SetGymnastDisplayRequest,
) (*pb.SetGymnastDisplayResponse, error) {

	log.Printf("SetGymnastDisplay: %s/%s/%s", req.Championship, req.Category, req.GymnastRut)

	globalDB := s.client.Database("global_db")
	collection := globalDB.Collection("gimnasta_activa")

	filter := bson.M{}
	update := bson.M{
		"$set": bson.M{
			"rut":        req.GymnastRut,
			"updated_at": time.Now().Format(time.RFC3339),
		},
	}

	opts := options.Update().SetUpsert(true)
	_, err := collection.UpdateOne(ctx, filter, update, opts)
	if err != nil {
		log.Printf("Error definiendo gymnasta en pantalla: %v", err)
		return &pb.SetGymnastDisplayResponse{Ok: false}, nil
	}

	return &pb.SetGymnastDisplayResponse{Ok: true}, nil
}

func (s *server) SetPublicGymnast(
	ctx context.Context,
	req *pb.SetPublicGymnastRequest,
) (*pb.SetGymnastVisibilityResponse, error) {

	log.Printf("SetPublicGymnast: %s/%s/%s", req.Championship, req.Category, req.GymnastRut)

	collection := s.db.Collection("public_gymnasts")
	filter := bson.M{
		"championship": req.Championship,
		"category":     req.Category,
		"rut":          req.GymnastRut,
	}

	update := bson.M{
		"$set": bson.M{
			"championship": req.Championship,
			"category":     req.Category,
			"rut":          req.GymnastRut,
			"is_public":    true,
			"updated_at":   time.Now().Format(time.RFC3339),
		},
	}

	opts := options.Update().SetUpsert(true)
	_, err := collection.UpdateOne(ctx, filter, update, opts)
	if err != nil {
		log.Printf("Error marcando gymnasta como pública: %v", err)
		return &pb.SetGymnastVisibilityResponse{}, err
	}

	return &pb.SetGymnastVisibilityResponse{
		GymnastRut: req.GymnastRut,
		UpdatedAt:  time.Now().Format(time.RFC3339),
		IsPublic:   true,
	}, nil
}

func (s *server) SetPrivateGymnast(
	ctx context.Context,
	req *pb.SetPrivateGymnastRequest,
) (*pb.SetGymnastVisibilityResponse, error) {

	log.Printf("SetPrivateGymnast: %s/%s/%s", req.Championship, req.Category, req.GymnastRut)

	collection := s.db.Collection("public_gymnasts")
	filter := bson.M{
		"championship": req.Championship,
		"category":     req.Category,
		"rut":          req.GymnastRut,
	}

	update := bson.M{
		"$set": bson.M{
			"is_public":  false,
			"updated_at": time.Now().Format(time.RFC3339),
		},
	}

	opts := options.Update().SetUpsert(true)
	_, err := collection.UpdateOne(ctx, filter, update, opts)
	if err != nil {
		log.Printf("Error marcando gymnasta como privada: %v", err)
		return &pb.SetGymnastVisibilityResponse{}, err
	}

	return &pb.SetGymnastVisibilityResponse{
		GymnastRut: req.GymnastRut,
		UpdatedAt:  time.Now().Format(time.RFC3339),
		IsPublic:   false,
	}, nil
}

func (s *server) SetPublicAllGymnasts(
	ctx context.Context,
	req *pb.SetPublicAllGymnastsRequest,
) (*pb.SetPublicAllGymnastsResponse, error) {

	log.Printf("SetPublicAllGymnasts: %s", req.Championship)

	collection := s.db.Collection("public_gymnasts")
	filter := bson.M{"championship": req.Championship}

	update := bson.M{
		"$set": bson.M{
			"is_public":  true,
			"updated_at": time.Now().Format(time.RFC3339),
		},
	}

	opts := options.Update().SetUpsert(false)
	_, err := collection.UpdateMany(ctx, filter, update, opts)
	if err != nil {
		log.Printf("Error publicando todas las gymnastas: %v", err)
		return &pb.SetPublicAllGymnastsResponse{Ok: false}, nil
	}

	return &pb.SetPublicAllGymnastsResponse{Ok: true}, nil
}

func (s *server) GetPublicResults(
	ctx context.Context,
	req *pb.GetPublicResultsRequest,
) (*pb.GetPublicResultsResponse, error) {

	log.Printf("GetPublicResults: %s/%s", req.Championship, req.Category)

	// Obtener list de gymnastas públicas
	publicCollection := s.db.Collection("public_gymnasts")
	publicFilter := bson.M{
		"championship": req.Championship,
		"category":     req.Category,
		"is_public":    true,
	}

	publicCursor, err := publicCollection.Find(ctx, publicFilter)
	if err != nil {
		log.Printf("Error obteniendo gymnastas públicas: %v", err)
		return nil, err
	}
	defer publicCursor.Close(ctx)

	var publicRuts []string
	for publicCursor.Next(ctx) {
		var doc bson.M
		if err := publicCursor.Decode(&doc); err != nil {
			continue
		}
		if rut, ok := doc["rut"].(string); ok {
			publicRuts = append(publicRuts, rut)
		}
	}

	// Obtener scores solo de gymnastas públicas
	// BD = campeonato, Colección = categoría
	championshipDB := s.client.Database(req.Championship)
	scoringCollection := championshipDB.Collection(req.Category)
	scoreFilter := bson.M{"rut": bson.M{"$in": publicRuts}}

	scoreCursor, err := scoringCollection.Find(ctx, scoreFilter)
	if err != nil {
		log.Printf("Error obteniendo scores: %v", err)
		return nil, err
	}
	defer scoreCursor.Close(ctx)

	var publicScores []*pb.PublicScore
	for scoreCursor.Next(ctx) {
		var score Score
		if err := scoreCursor.Decode(&score); err != nil {
			continue
		}
		publicScores = append(publicScores, &pb.PublicScore{
			GymnastRut: score.Rut,
			Db:         dbToFloat(score.Db),
			Da:         dbToFloat(score.Da),
			Descuento:  dbToFloat(score.Descuento),
			Total:      dbToFloat(score.Total),
		})
	}

	return &pb.GetPublicResultsResponse{
		Championship: req.Championship,
		Category:     req.Category,
		Scores:       publicScores,
	}, nil
}

// ============================================
// FUNCIONES AUXILIARES
// ============================================

func (s *server) calculateTotal(ctx context.Context, championship, category, rut string) {
	// BD = campeonato, Colección = categoría
	championshipDB := s.client.Database(championship)
	collection := championshipDB.Collection(category)

	var score Score
	err := collection.FindOne(ctx, bson.M{"rut": rut}).Decode(&score)
	if err != nil {
		return
	}

	// Calcular total si todos los valores existen
	if score.Db != nil && score.Da != nil && score.Descuento != nil {
		total := *score.Db + *score.Da - *score.Descuento
		collection.UpdateOne(ctx, bson.M{"rut": rut}, bson.M{"$set": bson.M{"total": total}})
	}
}

func dbToFloat(val *float64) float64 {
	if val == nil {
		return 0.0
	}
	return *val
}

func connectMongo(ctx context.Context, mongoURI string) (*mongo.Client, error) {
	client, err := mongo.Connect(ctx, options.Client().ApplyURI(mongoURI))
	if err != nil {
		return nil, err
	}

	if err := client.Ping(ctx, nil); err != nil {
		return nil, err
	}

	log.Println("Conectado a MongoDB")
	return client, nil
}

// ============================================
// MAIN
// ============================================

func main() {
	// Cargar variables de entorno desde .env
	err := godotenv.Load()
	if err != nil {
		log.Println("No se encontró archivo .env, usando variables de entorno del sistema")
	}

	// Obtener variables de entorno con valores por defecto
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
		dbName = "scoring_db"
	}

	grpcPort := os.Getenv("PORT")
	if grpcPort == "" {
		grpcPort = "50051"
	}

	// Construir URI de MongoDB
	mongoURI := fmt.Sprintf("mongodb://%s:%s", dbHost, dbPort)

	// Conectar a MongoDB
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	client, err := connectMongo(ctx, mongoURI)
	if err != nil {
		log.Fatalf("Error conectando a MongoDB: %v", err)
	}
	defer client.Disconnect(context.Background())

	// Crear servidor gRPC
	lis, err := net.Listen("tcp", fmt.Sprintf(":%s", grpcPort))
	if err != nil {
		log.Fatalf("Error escuchando: %v", err)
	}

	srv := grpc.NewServer()
	db := client.Database(dbName)

	pb.RegisterScoringServiceServer(srv, &server{
		client: client,
		db:     db,
	})

	reflection.Register(srv)

	log.Printf("Servidor gRPC corriendo en :%s y conectado a MongoDB (%s:%s/%s)", grpcPort, dbHost, dbPort, dbName)

	if err := srv.Serve(lis); err != nil {
		log.Fatalf("Error serviendo: %v", err)
	}
}
