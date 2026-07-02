package service

import (
	"context"
	"fmt"
	"log"
	"sort"

	"scoring-service/internal/model"
	"scoring-service/internal/repository"
	pb "scoring-service/pb"

	"github.com/google/uuid"
)

// Service contains the business logic for the scoring service.
type Service struct {
	repo *repository.Repository
}

// New creates a new Service with the given repository.
func New(repo *repository.Repository) *Service {
	return &Service{repo: repo}
}

// Health checks if the underlying MongoDB is reachable.
func (s *Service) Health(ctx context.Context) error {
	return s.repo.Ping(ctx)
}

// calculateAreaScore applies the scoring logic based on number of judges.
// Returns 10 - calculated_average.
func calculateAreaScore(scores []float64, numJudges int) float64 {
	if len(scores) == 0 {
		return 10.0
	}

	switch numJudges {
	case 1:
		return 10.0 - scores[0]
	case 2:
		avg := (scores[0] + scores[1]) / 2.0
		return 10.0 - avg
	case 3:
		avg := (scores[0] + scores[1] + scores[2]) / 3.0
		return 10.0 - avg
	case 4:
		sorted := make([]float64, len(scores))
		copy(sorted, scores)
		sort.Float64s(sorted)
		avg := (sorted[1] + sorted[2]) / 2.0
		return 10.0 - avg
	default:
		sum := 0.0
		for _, s := range scores {
			sum += s
		}
		return 10.0 - sum/float64(len(scores))
	}
}

// computeFinalTotal calculates the final score using the formula:
// DB + DA + (10 - Prom_A) + (10 - Prom_E) - Desc
func computeFinalTotal(db, da float64, a, e []float64, desc float64, numJudgesA, numJudgesE int) float64 {
	areaA := calculateAreaScore(a, numJudgesA)
	areaE := calculateAreaScore(e, numJudgesE)
	return db + da + areaA + areaE - desc
}

// resolveJudgeIndex determines the index of a judge in the A[] or E[] array.
// Currently returns 0 as the gateway handles judge-to-index mapping.
func resolveJudgeIndex(role, judgeRut, championship string) int {
	log.Printf("[SERVICE] resolveJudgeIndex: role=%s, judge=%s, championship=%s → 0 (gateway provides index)", role, judgeRut, championship)
	return 0
}

// toProtoScore converts a model.GymnastDocument to a protobuf Score.
func toProtoScore(doc model.GymnastDocument) *pb.Score {
	var dbVal, daVal, descVal, totalVal float64
	if doc.DB != nil {
		dbVal = *doc.DB
	}
	if doc.DA != nil {
		daVal = *doc.DA
	}
	if doc.Descuento != nil {
		descVal = *doc.Descuento
	}
	if doc.Total != nil {
		totalVal = *doc.Total
	}

	return &pb.Score{
		GymnastRut: doc.GymnastRut,
		Name:       "",
		Club:       "",
		Order:      0,
		Db:         dbVal,
		Da:         daVal,
		A:          doc.A,
		E:          doc.E,
		Desc:       descVal,
		Total:      totalVal,
		IsPublic:   doc.IsPublic,
	}
}

// toProtoPublicScore converts a model.GymnastDocument to a protobuf PublicScore (no A/E arrays).
func toProtoPublicScore(doc model.GymnastDocument) *pb.PublicScore {
	var dbVal, daVal, descVal, totalVal float64
	if doc.DB != nil {
		dbVal = *doc.DB
	}
	if doc.DA != nil {
		daVal = *doc.DA
	}
	if doc.Descuento != nil {
		descVal = *doc.Descuento
	}
	if doc.Total != nil {
		totalVal = *doc.Total
	}

	return &pb.PublicScore{
		GymnastRut: doc.GymnastRut,
		Name:       "",
		Club:       "",
		Order:      0,
		Db:         dbVal,
		Da:         daVal,
		Desc:       descVal,
		Total:      totalVal,
	}
}

// RecalculateGymnast fetches a gymnast's scores, computes the total, updates it in DB, and returns the Score.
func (s *Service) RecalculateGymnast(ctx context.Context, championship, category, rut string) (*pb.Score, error) {
	doc, err := s.repo.GetGymnast(ctx, championship, category, rut)
	if err != nil {
		log.Printf("[SERVICE] Error fetching gymnast for recalculation: %v", err)
		return nil, fmt.Errorf("gymnast %s not found in %s/%s: %w", rut, championship, category, err)
	}

	var dbVal, daVal, descVal float64
	if doc.DB != nil {
		dbVal = *doc.DB
	}
	if doc.DA != nil {
		daVal = *doc.DA
	}
	if doc.Descuento != nil {
		descVal = *doc.Descuento
	}

	total := computeFinalTotal(dbVal, daVal, doc.A, doc.E, descVal, len(doc.A), len(doc.E))

	if err := s.repo.UpdateTotal(ctx, championship, category, rut, total); err != nil {
		log.Printf("[SERVICE] Error updating total: %v", err)
	}

	return &pb.Score{
		GymnastRut: doc.GymnastRut,
		Name:       "",
		Club:       "",
		Order:      0,
		Db:         dbVal,
		Da:         daVal,
		A:          doc.A,
		E:          doc.E,
		Desc:       descVal,
		Total:      total,
		IsPublic:   doc.IsPublic,
	}, nil
}

// InitializeChampionship creates a championship with categories and gymnasts.
func (s *Service) InitializeChampionship(ctx context.Context, championship string, categories map[string][]model.GymnastDocument) error {
	return s.repo.InitializeChampionship(ctx, championship, categories)
}

func (s *Service) GetRosterImportStatus(ctx context.Context, importID string) (*pb.GetRosterImportStatusResponse, error) {
	ready, imported, championship, err := s.repo.GetRosterImportStatus(ctx, importID)
	if err != nil {
		return nil, err
	}
	return &pb.GetRosterImportStatusResponse{
		Ready: ready, Imported: imported, Championship: championship,
	}, nil
}

// StoreScore stores a single score and recalculates the total.
func (s *Service) StoreScore(
	ctx context.Context,
	championship, category, gymnastRut, role string,
	value float64,
	idempotencyKey, judgeRut string,
) (*pb.Score, error) {
	doc, err := s.repo.GetGymnast(ctx, championship, category, gymnastRut)
	if err != nil {
		return nil, err
	}
	db, da, desc := float64Ptr(doc.DB), float64Ptr(doc.DA), float64Ptr(doc.Descuento)
	a, e := append([]float64(nil), doc.A...), append([]float64(nil), doc.E...)
	switch role {
	case "db":
		db = value
	case "da":
		da = value
	case "a":
		a = append(a, value)
	case "e":
		e = append(e, value)
	case "desc":
		desc = value
	default:
		return nil, fmt.Errorf("unknown role: %s", role)
	}
	if idempotencyKey == "" {
		idempotencyKey = "legacy:" + uuid.NewString()
	}
	score, _, err := s.SubmitScorecard(
		ctx, championship, category, gymnastRut, judgeRut,
		db, da, a, e, desc, idempotencyKey,
	)
	return score, err
}

// SubmitScorecard validates and stores a complete scorecard atomically.
func (s *Service) SubmitScorecard(
	ctx context.Context,
	championship string,
	category string,
	gymnastRut string,
	judgeRut string,
	db float64,
	da float64,
	a []float64,
	e []float64,
	desc float64,
	idempotencyKey string,
) (*pb.Score, bool, error) {
	if championship == "" || category == "" || gymnastRut == "" {
		return nil, false, fmt.Errorf("championship, category and gymnast_rut are required")
	}
	if idempotencyKey == "" {
		return nil, false, fmt.Errorf("idempotency_key is required")
	}
	total := computeFinalTotal(db, da, a, e, desc, len(a), len(e))
	doc, replayed, err := s.repo.SubmitScorecard(
		ctx,
		championship,
		category,
		gymnastRut,
		db,
		da,
		append([]float64(nil), a...),
		append([]float64(nil), e...),
		desc,
		total,
		idempotencyKey,
	)
	if err != nil {
		return nil, false, err
	}
	log.Printf("[SERVICE] scorecard stored judge=%s aggregate=%s/%s/%s replayed=%t",
		judgeRut, championship, category, gymnastRut, replayed)
	return toProtoScore(*doc), replayed, nil
}

// UpdateScore updates a specific score and recalculates the total.
func (s *Service) UpdateScore(
	ctx context.Context,
	championship, category, gymnastRut, role string,
	index int32,
	value float64,
	idempotencyKey string,
) (*pb.Score, error) {
	doc, err := s.repo.GetGymnast(ctx, championship, category, gymnastRut)
	if err != nil {
		return nil, err
	}
	db, da, desc := float64Ptr(doc.DB), float64Ptr(doc.DA), float64Ptr(doc.Descuento)
	a, e := append([]float64(nil), doc.A...), append([]float64(nil), doc.E...)
	switch role {
	case "db":
		db = value
	case "da":
		da = value
	case "desc":
		desc = value
	case "a":
		if index < 0 || int(index) >= len(a) {
			return nil, fmt.Errorf("artistic score index %d is out of range", index)
		}
		a[index] = value
	case "e":
		if index < 0 || int(index) >= len(e) {
			return nil, fmt.Errorf("execution score index %d is out of range", index)
		}
		e[index] = value
	default:
		return nil, fmt.Errorf("unknown role: %s", role)
	}
	if idempotencyKey == "" {
		idempotencyKey = "legacy:" + uuid.NewString()
	}
	score, _, err := s.SubmitScorecard(
		ctx, championship, category, gymnastRut, "",
		db, da, a, e, desc, idempotencyKey,
	)
	return score, err
}

// GetFinalResults returns all gymnasts in a category with full scores.
func (s *Service) GetFinalResults(ctx context.Context, championship, category string) ([]*pb.Score, error) {
	docs, err := s.repo.GetAllGymnasts(ctx, championship, category)
	if err != nil {
		return nil, err
	}

	scores := make([]*pb.Score, len(docs))
	for i, doc := range docs {
		scores[i] = toProtoScore(doc)
	}
	return scores, nil
}

// GetGymnastDisplay returns the active gymnast's scores for a category.
func (s *Service) GetGymnastDisplay(ctx context.Context, championship, category string) (*pb.GetGymnastDisplayResponse, error) {
	active, err := s.repo.GetActiveGymnastByCategory(ctx, category)
	if err != nil {
		if err.Error() == "mongo: no documents in result" {
			return &pb.GetGymnastDisplayResponse{}, nil
		}
		return nil, err
	}

	doc, err := s.repo.GetGymnast(ctx, championship, category, active.Rut)
	if err != nil {
		return &pb.GetGymnastDisplayResponse{}, nil
	}

	var dbVal, daVal, descVal, totalVal float64
	if doc.DB != nil {
		dbVal = *doc.DB
	}
	if doc.DA != nil {
		daVal = *doc.DA
	}
	if doc.Descuento != nil {
		descVal = *doc.Descuento
	}
	if doc.Total != nil {
		totalVal = *doc.Total
	}

	return &pb.GetGymnastDisplayResponse{
		GymnastRut: doc.GymnastRut,
		Name:       "",
		Club:       "",
		Db:         dbVal,
		Da:         daVal,
		A:          doc.A,
		E:          doc.E,
		Desc:       descVal,
		Total:      totalVal,
	}, nil
}

// SetGymnastDisplay sets the active gymnast for a banca.
func (s *Service) SetGymnastDisplay(ctx context.Context, gymnastRut, category, championship string, banca int32) error {
	return s.repo.SetGymnastDisplay(ctx, gymnastRut, category, championship, banca)
}

// GetActiveGymnast returns the active gymnast for a banca.
func (s *Service) GetActiveGymnast(ctx context.Context, banca int32) (*pb.GetActiveGymnastResponse, error) {
	active, err := s.repo.GetActiveGymnastByBanca(ctx, banca)
	if err != nil {
		if err.Error() == "mongo: no documents in result" {
			return &pb.GetActiveGymnastResponse{}, nil
		}
		return nil, err
	}

	return &pb.GetActiveGymnastResponse{
		GymnastRut:   active.Rut,
		Name:         "",
		Club:         "",
		Category:     active.Category,
		Championship: active.Championship,
		Banca:        active.Banca,
	}, nil
}

// SetPublicGymnast marks a gymnast as public.
func (s *Service) SetPublicGymnast(ctx context.Context, championship, category, gymnastRut string) (string, error) {
	return s.repo.SetPublicGymnast(ctx, championship, category, gymnastRut)
}

// SetPrivateGymnast marks a gymnast as private.
func (s *Service) SetPrivateGymnast(ctx context.Context, championship, category, gymnastRut string) (string, error) {
	return s.repo.SetPrivateGymnast(ctx, championship, category, gymnastRut)
}

// SetPublicAllGymnasts marks all gymnasts in a championship as public.
func (s *Service) SetPublicAllGymnasts(ctx context.Context, championship string) (int32, error) {
	return s.repo.SetPublicAllGymnasts(ctx, championship)
}

// GetPublicResults returns scores of public gymnasts (without A/E arrays).
func (s *Service) GetPublicResults(ctx context.Context, championship, category string) ([]*pb.PublicScore, error) {
	ruts, err := s.repo.GetPublicRuts(ctx, championship, category)
	if err != nil {
		return nil, err
	}

	if len(ruts) == 0 {
		return []*pb.PublicScore{}, nil
	}

	docs, err := s.repo.GetAllGymnasts(ctx, championship, category)
	if err != nil {
		return nil, err
	}

	rutSet := make(map[string]bool)
	for _, r := range ruts {
		rutSet[r] = true
	}

	var scores []*pb.PublicScore
	for _, doc := range docs {
		if rutSet[doc.GymnastRut] {
			scores = append(scores, toProtoPublicScore(doc))
		}
	}
	return scores, nil
}

// GetCategoryRanking returns gymnasts sorted by total descending.
func (s *Service) GetCategoryRanking(ctx context.Context, championship, category string) ([]*pb.RankedGymnast, error) {
	docs, err := s.repo.GetAllGymnasts(ctx, championship, category)
	if err != nil {
		return nil, err
	}

	sort.Slice(docs, func(i, j int) bool {
		totalI := float64Ptr(docs[i].Total)
		totalJ := float64Ptr(docs[j].Total)
		return totalI > totalJ
	})

	ranking := make([]*pb.RankedGymnast, len(docs))
	for i, doc := range docs {
		ranking[i] = &pb.RankedGymnast{
			Position: int32(i + 1),
			Name:     "",
			Club:     "",
			Total:    float64Ptr(doc.Total),
		}
	}
	return ranking, nil
}

func float64Ptr(val *float64) float64 {
	if val == nil {
		return 0.0
	}
	return *val
}
