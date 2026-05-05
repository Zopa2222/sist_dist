package main

import (
	"context"
	"fmt"
	"log"
	"net"
	"os"
	"sort"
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
	pb.UnimplementedScoringServer
	client    *mongo.Client
	scoringDB *mongo.Database // for public_gymnasts collection
}

// ============================================
// ESTRUCTURAS PARA MONGODB
// ============================================

type GymnastDocument struct {
	GymnastRut string    `bson:"gymnast_rut"`
	Name       string    `bson:"name"`
	Club       string    `bson:"club"`
	Order      int32     `bson:"order"`
	DB         *float64  `bson:"db"`
	DA         *float64  `bson:"da"`
	A          []float64 `bson:"a"`
	E          []float64 `bson:"e"`
	Descuento  *float64  `bson:"descuento"`
	Total      *float64  `bson:"total"`
	IsPublic   bool      `bson:"is_public"`
}

type GymnastActive struct {
	Rut         string `bson:"rut"`
	Banca       int32  `bson:"banca"`
	Category    string `bson:"category"`
	Championship string `bson:"championship"`
	UpdatedAt   string `bson:"updated_at"`
}

type PublicGymnast struct {
	Championship string `bson:"championship"`
	Category     string `bson:"category"`
	Rut          string `bson:"rut"`
	IsPublic     bool   `bson:"is_public"`
	UpdatedAt    string `bson:"updated_at"`
}

// ============================================
// FUNCIONES AUXILIARES DE CÁLCULO
// ============================================

func calculateAreaScore(scores []float64, numJudges int) float64 {
	if len(scores) == 0 {
		return 10.0
	}

	switch numJudges {
	case 1:
		// 1 judge: use the score directly
		return 10.0 - scores[0]
	case 2:
		// 2 judges: average both scores
		avg := (scores[0] + scores[1]) / 2.0
		return 10.0 - avg
	case 3:
		// 3 judges: average all 3 scores
		avg := (scores[0] + scores[1] + scores[2]) / 3.0
		return 10.0 - avg
	case 4:
		// 4 judges: discard highest and lowest, average the 2 middle ones
		sorted := make([]float64, len(scores))
		copy(sorted, scores)
		sort.Float64s(sorted)
		avg := (sorted[1] + sorted[2]) / 2.0
		return 10.0 - avg
	default:
		// For more than 4, use all scores averaged
		sum := 0.0
		for _, s := range scores {
			sum += s
		}
		avg := sum / float64(len(scores))
		return 10.0 - avg
	}
}

func computeFinalTotal(db, da float64, a, e []float64, desc float64, numJudgesA, numJudgesE int) float64 {
	areaA := calculateAreaScore(a, numJudgesA)
	areaE := calculateAreaScore(e, numJudgesE)
	total := db + da + areaA + areaE - desc
	return total
}

// resolveJudgeIndex determina el índice de posición de un juez dentro del array A[] o E[]
// según el orden en que fue registrado en el roster.
// Nota arquitectónica: El scoring-service no tiene acceso directo al roster-service;
// esta función es un placeholder que retorna 0 por defecto, ya que el gateway
// es el encargado de manejar el mapeo juez-índice y enviar el índice correcto
// en las solicitudes UpdateScore. El orden de inserción con $push en StoreScore
// determina el índice, pero sin acceso al roster, no podemos resolverlo aquí.
func resolveJudgeIndex(role, judgeRut, championship string) int {
	log.Printf("resolveJudgeIndex: placeholder function called for role=%s, judge=%s, championship=%s; returning 0 (gateway should provide index)", role, judgeRut, championship)
	return 0
}

func float64Ptr(v float64) *float64 {
	return &v
}

func (s *server) recalculateGymnast(ctx context.Context, championship, category, rut string) *pb.Score {
	championshipDB := s.client.Database(championship)
	collection := championshipDB.Collection(category)

	var doc GymnastDocument
	err := collection.FindOne(ctx, bson.M{"gymnast_rut": rut}).Decode(&doc)
	if err != nil {
		log.Printf("Error fetching gymnast for recalculation: %v", err)
		return nil
	}

	// Calculate total if we have the necessary values
	var total float64
	var dbValue, daValue, descValue float64
	var numJudgesA, numJudgesE int

	if doc.DB != nil {
		dbValue = *doc.DB
	}
	if doc.DA != nil {
		daValue = *doc.DA
	}
	if doc.Descuento != nil {
		descValue = *doc.Descuento
	}
	if len(doc.A) > 0 {
		numJudgesA = len(doc.A)
	}
	if len(doc.E) > 0 {
		numJudgesE = len(doc.E)
	}

	total = computeFinalTotal(dbValue, daValue, doc.A, doc.E, descValue, numJudgesA, numJudgesE)

	// Update the total in MongoDB
	_, err = collection.UpdateOne(ctx,
		bson.M{"gymnast_rut": rut},
		bson.M{"$set": bson.M{"total": total}})
	if err != nil {
		log.Printf("Error updating total: %v", err)
	}

	// Return the updated score
	return &pb.Score{
		GymnastRut: doc.GymnastRut,
		Name:       doc.Name,
		Club:       doc.Club,
		Order:      doc.Order,
		Db:         dbValue,
		Da:         daValue,
		A:          doc.A,
		E:          doc.E,
		Descuento:  descValue,
		Total:      total,
		IsPublic:   doc.IsPublic,
	}
}

func toProtoScore(doc GymnastDocument) *pb.Score {
	var dbValue, daValue, descValue, totalValue float64
	if doc.DB != nil {
		dbValue = *doc.DB
	}
	if doc.DA != nil {
		daValue = *doc.DA
	}
	if doc.Descuento != nil {
		descValue = *doc.Descuento
	}
	if doc.Total != nil {
		totalValue = *doc.Total
	}

	return &pb.Score{
		GymnastRut: doc.GymnastRut,
		Name:       doc.Name,
		Club:       doc.Club,
		Order:      doc.Order,
		Db:         dbValue,
		Da:         daValue,
		A:          doc.A,
		E:          doc.E,
		Descuento:  descValue,
		Total:      totalValue,
		IsPublic:   doc.IsPublic,
	}
}

// ============================================
// MÉTODOS DEL SERVIDOR gRPC
// ============================================

func (s *server) InitializeChampionship(
	ctx context.Context,
	req *pb.InitializeChampionshipRequest,
) (*pb.InitializeChampionshipResponse, error) {

	log.Printf("InitializeChampionship: %s", req.Championship)

	championshipDB := s.client.Database(req.Championship)

	for _, cat := range req.Categories {
		collection := championshipDB.Collection(cat.Category)

		// Create index on gymnast_rut
		indexModel := mongo.IndexModel{
			Keys: bson.D{{Key: "gymnast_rut", Value: 1}},
		}
		_, err := collection.Indexes().CreateOne(ctx, indexModel)
		if err != nil {
			log.Printf("Error creating index for %s: %v", cat.Category, err)
		}

		// Insert one document per gymnast
		for _, gymnast := range cat.Gymnasts {
			doc := GymnastDocument{
				GymnastRut: gymnast.GymnastRut,
				Name:       gymnast.Name,
				Club:       gymnast.Club,
				Order:      gymnast.Order,
				DB:         nil,
				DA:         nil,
				A:          []float64{},
				E:          []float64{},
				Descuento:  nil,
				Total:      nil,
				IsPublic:   false,
			}

			_, err := collection.InsertOne(ctx, doc)
			if err != nil {
				log.Printf("Error inserting gymnast %s: %v", gymnast.GymnastRut, err)
			}
		}
	}

	return &pb.InitializeChampionshipResponse{
		Ok: true,
	}, nil
}

func (s *server) StoreScore(
	ctx context.Context,
	req *pb.StoreScoreRequest,
) (*pb.StoreScoreResponse, error) {

	log.Printf("StoreScore: %s/%s/%s role=%s value=%v", req.Championship, req.Category, req.GymnastRut, req.Role, req.Puntaje)

	championshipDB := s.client.Database(req.Championship)
	collection := championshipDB.Collection(req.Category)

	filter := bson.M{"gymnast_rut": req.GymnastRut}

	var updateDoc bson.M
	switch req.Role {
	case "db":
		updateDoc = bson.M{"$set": bson.M{"db": req.Puntaje}}
	case "da":
		updateDoc = bson.M{"$set": bson.M{"da": req.Puntaje}}
	case "a":
		updateDoc = bson.M{"$push": bson.M{"a": req.Puntaje}}
	case "e":
		updateDoc = bson.M{"$push": bson.M{"e": req.Puntaje}}
	case "desc":
		updateDoc = bson.M{"$set": bson.M{"descuento": req.Puntaje}}
	default:
		return &pb.StoreScoreResponse{Ok: false}, nil
	}

	_, err := collection.UpdateOne(ctx, filter, updateDoc)
	if err != nil {
		log.Printf("Error storing score: %v", err)
		return &pb.StoreScoreResponse{Ok: false}, nil
	}

	// Recalculate total
	score := s.recalculateGymnast(ctx, req.Championship, req.Category, req.GymnastRut)

	return &pb.StoreScoreResponse{
		Ok:           true,
		ScoreSummary: score,
	}, nil
}

func (s *server) UpdateScore(
	ctx context.Context,
	req *pb.UpdateScoreRequest,
) (*pb.UpdateScoreResponse, error) {

	log.Printf("UpdateScore: %s/%s/%s role=%s index=%d value=%v", req.Championship, req.Category, req.GymnastRut, req.Role, req.Index, req.Puntaje)

	championshipDB := s.client.Database(req.Championship)
	collection := championshipDB.Collection(req.Category)

	filter := bson.M{"gymnast_rut": req.GymnastRut}

	var updateDoc bson.M
	switch req.Role {
	case "db":
		updateDoc = bson.M{"$set": bson.M{"db": req.Puntaje}}
	case "da":
		updateDoc = bson.M{"$set": bson.M{"da": req.Puntaje}}
	case "desc":
		updateDoc = bson.M{"$set": bson.M{"descuento": req.Puntaje}}
	case "a":
		// Update specific index in array a
		updateDoc = bson.M{"$set": bson.M{fmt.Sprintf("a.%d", req.Index): req.Puntaje}}
	case "e":
		// Update specific index in array e
		updateDoc = bson.M{"$set": bson.M{fmt.Sprintf("e.%d", req.Index): req.Puntaje}}
	default:
		return &pb.UpdateScoreResponse{Ok: false}, nil
	}

	_, err := collection.UpdateOne(ctx, filter, updateDoc)
	if err != nil {
		log.Printf("Error updating score: %v", err)
		return &pb.UpdateScoreResponse{Ok: false}, nil
	}

	// Recalculate total
	score := s.recalculateGymnast(ctx, req.Championship, req.Category, req.GymnastRut)

	return &pb.UpdateScoreResponse{
		Ok:           true,
		ScoreSummary: score,
	}, nil
}

func (s *server) GetFinalResults(
	ctx context.Context,
	req *pb.GetFinalResultsRequest,
) (*pb.GetFinalResultsResponse, error) {

	log.Printf("GetFinalResults: %s/%s", req.Championship, req.Category)

	championshipDB := s.client.Database(req.Championship)
	collection := championshipDB.Collection(req.Category)

	cursor, err := collection.Find(ctx, bson.M{})
	if err != nil {
		log.Printf("Error getting results: %v", err)
		return nil, err
	}
	defer cursor.Close(ctx)

	var docs []GymnastDocument
	if err = cursor.All(ctx, &docs); err != nil {
		log.Printf("Error decoding results: %v", err)
		return nil, err
	}

	var scores []*pb.Score
	for _, doc := range docs {
		scores = append(scores, toProtoScore(doc))
	}

	return &pb.GetFinalResultsResponse{
		Gymnasts: scores,
	}, nil
}

func (s *server) GetGymnastDisplay(
	ctx context.Context,
	req *pb.GetGymnastDisplayRequest,
) (*pb.GetGymnastDisplayResponse, error) {

	log.Printf("GetGymnastDisplay: %s/%s", req.Championship, req.Category)

	globalDB := s.client.Database("global_db")
	collection := globalDB.Collection("gimnasta_activa")

	var active GymnastActive
	err := collection.FindOne(ctx, bson.M{"category": req.Category}).Decode(&active)
	if err != nil {
		if err == mongo.ErrNoDocuments {
			return &pb.GetGymnastDisplayResponse{}, nil
		}
		log.Printf("Error getting active gymnast: %v", err)
		return nil, err
	}

	// Get score from championship/category collection
	championshipDB := s.client.Database(req.Championship)
	scoringCollection := championshipDB.Collection(req.Category)

	var doc GymnastDocument
	err = scoringCollection.FindOne(ctx, bson.M{"gymnast_rut": active.Rut}).Decode(&doc)
	if err != nil {
		if err == mongo.ErrNoDocuments {
			return &pb.GetGymnastDisplayResponse{}, nil
		}
		log.Printf("Error getting score: %v", err)
		return nil, err
	}

	return &pb.GetGymnastDisplayResponse{
		GymnastRut: doc.GymnastRut,
		Name:       doc.Name,
		Club:       doc.Club,
		Db:         dbToFloat(doc.DB),
		Da:         dbToFloat(doc.DA),
		A:          doc.A,
		E:          doc.E,
		Descuento:  dbToFloat(doc.Descuento),
		Total:      dbToFloat(doc.Total),
	}, nil
}

func (s *server) SetGymnastDisplay(
	ctx context.Context,
	req *pb.SetGymnastDisplayRequest,
) (*pb.SetGymnastDisplayResponse, error) {

	log.Printf("SetGymnastDisplay: %s/%s/%s banca=%d", req.Championship, req.Category, req.GymnastRut, req.Banca)

	globalDB := s.client.Database("global_db")
	collection := globalDB.Collection("gimnasta_activa")

	filter := bson.M{}
	update := bson.M{
		"$set": bson.M{
			"rut":         req.GymnastRut,
			"banca":       req.Banca,
			"category":    req.Category,
			"championship": req.Championship,
			"updated_at":  time.Now().Format(time.RFC3339),
		},
	}

	opts := options.Update().SetUpsert(true)
	_, err := collection.UpdateOne(ctx, filter, update, opts)
	if err != nil {
		log.Printf("Error setting gymnast display: %v", err)
		return &pb.SetGymnastDisplayResponse{Ok: false}, nil
	}

	return &pb.SetGymnastDisplayResponse{Ok: true}, nil
}

func (s *server) GetActiveGymnast(
	ctx context.Context,
	req *pb.GetActiveGymnastRequest,
) (*pb.GetActiveGymnastResponse, error) {

	log.Printf("GetActiveGymnast: banca=%d", req.Banca)

	globalDB := s.client.Database("global_db")
	collection := globalDB.Collection("gimnasta_activa")

	var active GymnastActive
	err := collection.FindOne(ctx, bson.M{"banca": req.Banca}).Decode(&active)
	if err != nil {
		if err == mongo.ErrNoDocuments {
			return &pb.GetActiveGymnastResponse{}, nil
		}
		log.Printf("Error getting active gymnast: %v", err)
		return nil, err
	}

	// Get gymnast details from championship/category collection
	championshipDB := s.client.Database(active.Championship)
	scoringCollection := championshipDB.Collection(active.Category)

	var doc GymnastDocument
	err = scoringCollection.FindOne(ctx, bson.M{"gymnast_rut": active.Rut}).Decode(&doc)
	if err != nil {
		if err == mongo.ErrNoDocuments {
			return &pb.GetActiveGymnastResponse{
				GymnastRut: active.Rut,
				Category:    active.Category,
			}, nil
		}
		log.Printf("Error getting gymnast details: %v", err)
		return nil, err
	}

	return &pb.GetActiveGymnastResponse{
		GymnastRut: active.Rut,
		Name:       doc.Name,
		Club:       doc.Club,
		Category:   active.Category,
	}, nil
}

func (s *server) SetPublicGymnast(
	ctx context.Context,
	req *pb.SetPublicGymnastRequest,
) (*pb.SetPublicGymnastResponse, error) {

	log.Printf("SetPublicGymnast: %s/%s/%s", req.Championship, req.Category, req.GymnastRut)

	collection := s.scoringDB.Collection("public_gymnasts")
	filter := bson.M{
		"championship": req.Championship,
		"category":     req.Category,
		"rut":          req.GymnastRut,
	}

	now := time.Now().Format(time.RFC3339)
	update := bson.M{
		"$set": bson.M{
			"championship": req.Championship,
			"category":     req.Category,
			"rut":          req.GymnastRut,
			"is_public":    true,
			"updated_at":   now,
		},
	}

	opts := options.Update().SetUpsert(true)
	_, err := collection.UpdateOne(ctx, filter, update, opts)
	if err != nil {
		log.Printf("Error setting public gymnast: %v", err)
		return &pb.SetPublicGymnastResponse{}, err
	}

	return &pb.SetPublicGymnastResponse{
		Ok:        true,
		UpdatedAt: now,
	}, nil
}

func (s *server) SetPrivateGymnast(
	ctx context.Context,
	req *pb.SetPrivateGymnastRequest,
) (*pb.SetPrivateGymnastResponse, error) {

	log.Printf("SetPrivateGymnast: %s/%s/%s", req.Championship, req.Category, req.GymnastRut)

	collection := s.scoringDB.Collection("public_gymnasts")
	filter := bson.M{
		"championship": req.Championship,
		"category":     req.Category,
		"rut":          req.GymnastRut,
	}

	now := time.Now().Format(time.RFC3339)
	update := bson.M{
		"$set": bson.M{
			"is_public":  false,
			"updated_at": now,
		},
	}

	opts := options.Update().SetUpsert(true)
	_, err := collection.UpdateOne(ctx, filter, update, opts)
	if err != nil {
		log.Printf("Error setting private gymnast: %v", err)
		return &pb.SetPrivateGymnastResponse{}, err
	}

	return &pb.SetPrivateGymnastResponse{
		Ok:        true,
		UpdatedAt: now,
	}, nil
}

func (s *server) SetPublicAllGymnasts(
	ctx context.Context,
	req *pb.SetPublicAllGymnastsRequest,
) (*pb.SetPublicAllGymnastsResponse, error) {

	log.Printf("SetPublicAllGymnasts: %s", req.Championship)

	collection := s.scoringDB.Collection("public_gymnasts")
	filter := bson.M{"championship": req.Championship}

	now := time.Now().Format(time.RFC3339)
	update := bson.M{
		"$set": bson.M{
			"is_public":  true,
			"updated_at": now,
		},
	}

	result, err := collection.UpdateMany(ctx, filter, update)
	if err != nil {
		log.Printf("Error setting all gymnasts public: %v", err)
		return &pb.SetPublicAllGymnastsResponse{Ok: false}, nil
	}

	affected := int32(0)
	if result != nil {
		affected = int32(result.ModifiedCount)
	}

	return &pb.SetPublicAllGymnastsResponse{
		Ok:       true,
		Affected: affected,
	}, nil
}

func (s *server) GetPublicResults(
	ctx context.Context,
	req *pb.GetPublicResultsRequest,
) (*pb.GetPublicResultsResponse, error) {

	log.Printf("GetPublicResults: %s/%s", req.Championship, req.Category)

	// Get list of public gymnasts
	publicCollection := s.scoringDB.Collection("public_gymnasts")
	publicFilter := bson.M{
		"championship": req.Championship,
		"category":     req.Category,
		"is_public":    true,
	}

	publicCursor, err := publicCollection.Find(ctx, publicFilter)
	if err != nil {
		log.Printf("Error getting public gymnasts: %v", err)
		return nil, err
	}
	defer publicCursor.Close(ctx)

	var publicRuts []string
	for publicCursor.Next(ctx) {
		var doc PublicGymnast
		if err := publicCursor.Decode(&doc); err != nil {
			continue
		}
		publicRuts = append(publicRuts, doc.Rut)
	}

	if len(publicRuts) == 0 {
		return &pb.GetPublicResultsResponse{
			Gymnasts: []*pb.PublicScore{},
		}, nil
	}

	// Get scores only for public gymnasts
	championshipDB := s.client.Database(req.Championship)
	scoringCollection := championshipDB.Collection(req.Category)
	scoreFilter := bson.M{"gymnast_rut": bson.M{"$in": publicRuts}}

	scoreCursor, err := scoringCollection.Find(ctx, scoreFilter)
	if err != nil {
		log.Printf("Error getting scores: %v", err)
		return nil, err
	}
	defer scoreCursor.Close(ctx)

	var publicScores []*pb.PublicScore
	for scoreCursor.Next(ctx) {
		var doc GymnastDocument
		if err := scoreCursor.Decode(&doc); err != nil {
			continue
		}
		publicScores = append(publicScores, &pb.PublicScore{
			GymnastRut: doc.GymnastRut,
			Name:       doc.Name,
			Club:       doc.Club,
			Order:      doc.Order,
			Db:         dbToFloat(doc.DB),
			Da:         dbToFloat(doc.DA),
			Descuento:  dbToFloat(doc.Descuento),
			Total:      dbToFloat(doc.Total),
		})
	}

	return &pb.GetPublicResultsResponse{
		Gymnasts: publicScores,
	}, nil
}

func (s *server) GetCategoryRanking(
	ctx context.Context,
	req *pb.GetCategoryRankingRequest,
) (*pb.GetCategoryRankingResponse, error) {

	log.Printf("GetCategoryRanking: %s/%s", req.Championship, req.Category)

	championshipDB := s.client.Database(req.Championship)
	collection := championshipDB.Collection(req.Category)

	cursor, err := collection.Find(ctx, bson.M{})
	if err != nil {
		log.Printf("Error getting gymnasts for ranking: %v", err)
		return nil, err
	}
	defer cursor.Close(ctx)

	var docs []GymnastDocument
	if err = cursor.All(ctx, &docs); err != nil {
		log.Printf("Error decoding gymnasts: %v", err)
		return nil, err
	}

	// Sort by total descending
	sort.Slice(docs, func(i, j int) bool {
		totalI := dbToFloat(docs[i].Total)
		totalJ := dbToFloat(docs[j].Total)
		return totalI > totalJ
	})

	var ranking []*pb.RankedGymnast
	for i, doc := range docs {
		ranking = append(ranking, &pb.RankedGymnast{
			Position: int32(i + 1),
			Name:     doc.Name,
			Club:     doc.Club,
			Total:    dbToFloat(doc.Total),
		})
	}

	return &pb.GetCategoryRankingResponse{
		Ranking: ranking,
	}, nil
}

// ============================================
// FUNCIONES AUXILIARES
// ============================================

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

	log.Println("Connected to MongoDB")
	return client, nil
}

// ============================================
// MAIN
// ============================================

func main() {
	err := godotenv.Load()
	if err != nil {
		log.Println("No .env file found, using system environment variables")
	}

	dbHost := os.Getenv("DB_HOST")
	if dbHost == "" {
		dbHost = "localhost"
	}

	dbPort := os.Getenv("DB_PORT")
	if dbPort == "" {
		dbPort = "27017"
	}

	scoringDBName := os.Getenv("SCORING_DB_NAME")
	if scoringDBName == "" {
		scoringDBName = "scoring_db"
	}

	grpcPort := os.Getenv("PORT")
	if grpcPort == "" {
		grpcPort = "8003"
	}

	mongoURI := fmt.Sprintf("mongodb://%s:%s", dbHost, dbPort)

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	client, err := connectMongo(ctx, mongoURI)
	if err != nil {
		log.Fatalf("Error connecting to MongoDB: %v", err)
	}
	defer client.Disconnect(context.Background())

	lis, err := net.Listen("tcp", fmt.Sprintf(":%s", grpcPort))
	if err != nil {
		log.Fatalf("Error listening: %v", err)
	}

	srv := grpc.NewServer()
	scoringDB := client.Database(scoringDBName)

	pb.RegisterScoringServer(srv, &server{
		client:    client,
		scoringDB: scoringDB,
	})

	reflection.Register(srv)

	log.Printf("gRPC server running on :%s and connected to MongoDB (%s:%s/%s)", grpcPort, dbHost, dbPort, scoringDBName)

	if err := srv.Serve(lis); err != nil {
		log.Fatalf("Error serving: %v", err)
	}
}
