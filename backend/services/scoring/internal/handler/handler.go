package handler

import (
	"context"
	"fmt"
	"log"

	"scoring-service/internal/model"
	"scoring-service/internal/service"
	pb "scoring-service/pb"

	"google.golang.org/grpc/health/grpc_health_v1"
)

// Handler implements the gRPC ScoringServiceServer and HealthServer interfaces.
type Handler struct {
	pb.UnimplementedScoringServiceServer
	grpc_health_v1.UnimplementedHealthServer
	svc *service.Service
}

// New creates a new Handler with the given service.
func New(svc *service.Service) *Handler {
	return &Handler{svc: svc}
}

// InitializeChampionship creates a championship with categories and gymnasts.
func (h *Handler) InitializeChampionship(ctx context.Context, req *pb.InitializeChampionshipRequest) (*pb.InitializeChampionshipResponse, error) {
	log.Printf("[HANDLER] InitializeChampionship: %s", req.Championship)

	categories := make(map[string][]model.GymnastDocument)
	for _, cat := range req.Categories {
		gymnasts := make([]model.GymnastDocument, len(cat.Gymnasts))
		for i, g := range cat.Gymnasts {
			gymnasts[i] = model.GymnastDocument{
				GymnastRut: g.GymnastRut,
				A:          []float64{},
				E:          []float64{},
			}
		}
		categories[cat.Category] = gymnasts
	}

	if err := h.svc.InitializeChampionship(ctx, req.Championship, categories); err != nil {
		log.Printf("[HANDLER] Error initializing championship: %v", err)
		return nil, err
	}

	return &pb.InitializeChampionshipResponse{
		Championship: req.Championship,
	}, nil
}

func (h *Handler) GetRosterImportStatus(ctx context.Context, req *pb.GetRosterImportStatusRequest) (*pb.GetRosterImportStatusResponse, error) {
	return h.svc.GetRosterImportStatus(ctx, req.ImportId)
}

// StoreScore stores a single score and recalculates the total.
func (h *Handler) StoreScore(ctx context.Context, req *pb.StoreScoreRequest) (*pb.StoreScoreResponse, error) {
	log.Printf("[HANDLER] StoreScore: %s/%s/%s role=%s value=%v", req.Championship, req.Category, req.GymnastRut, req.Role, req.Puntaje)

	score, err := h.svc.StoreScore(
		ctx,
		req.Championship,
		req.Category,
		req.GymnastRut,
		req.Role,
		req.Puntaje,
		req.IdempotencyKey,
		req.JudgeRut,
	)
	if err != nil {
		log.Printf("[HANDLER] Error storing score: %v", err)
		return &pb.StoreScoreResponse{Ok: false}, err
	}
	if score == nil {
		log.Printf("[HANDLER] StoreScore returned nil score without error")
		return &pb.StoreScoreResponse{Ok: false}, fmt.Errorf("internal error: nil score")
	}

	return &pb.StoreScoreResponse{
		Ok: true,
		ScoreSummary: &pb.ScoreSummary{
			Db:    score.Db,
			Da:    score.Da,
			A:     score.A,
			E:     score.E,
			Desc:  score.Desc,
			Total: score.Total,
		},
	}, nil
}

func (h *Handler) SubmitScorecard(ctx context.Context, req *pb.SubmitScorecardRequest) (*pb.SubmitScorecardResponse, error) {
	score, replayed, err := h.svc.SubmitScorecard(
		ctx,
		req.Championship,
		req.Category,
		req.GymnastRut,
		req.JudgeRut,
		req.Db,
		req.Da,
		req.A,
		req.E,
		req.Desc,
		req.IdempotencyKey,
	)
	if err != nil {
		return &pb.SubmitScorecardResponse{Ok: false}, err
	}
	return &pb.SubmitScorecardResponse{
		Ok:       true,
		Replayed: replayed,
		ScoreSummary: &pb.ScoreSummary{
			Db: score.Db, Da: score.Da, A: score.A, E: score.E,
			Desc: score.Desc, Total: score.Total,
		},
	}, nil
}

// UpdateScore updates a specific score and recalculates the total.
func (h *Handler) UpdateScore(ctx context.Context, req *pb.UpdateScoreRequest) (*pb.UpdateScoreResponse, error) {
	log.Printf("[HANDLER] UpdateScore: %s/%s/%s role=%s index=%d value=%v", req.Championship, req.Category, req.GymnastRut, req.Role, req.Index, req.Puntaje)

	score, err := h.svc.UpdateScore(
		ctx,
		req.Championship,
		req.Category,
		req.GymnastRut,
		req.Role,
		req.Index,
		req.Puntaje,
		req.IdempotencyKey,
	)
	if err != nil {
		log.Printf("[HANDLER] Error updating score: %v", err)
		return &pb.UpdateScoreResponse{Ok: false}, err
	}
	if score == nil {
		log.Printf("[HANDLER] UpdateScore returned nil score without error")
		return &pb.UpdateScoreResponse{Ok: false}, fmt.Errorf("internal error: nil score")
	}

	return &pb.UpdateScoreResponse{
		Ok: true,
		ScoreSummary: &pb.ScoreSummary{
			Db:    score.Db,
			Da:    score.Da,
			A:     score.A,
			E:     score.E,
			Desc:  score.Desc,
			Total: score.Total,
		},
	}, nil
}

// GetFinalResults returns all gymnasts in a category with full scores.
func (h *Handler) GetFinalResults(ctx context.Context, req *pb.GetFinalResultsRequest) (*pb.GetFinalResultsResponse, error) {
	log.Printf("[HANDLER] GetFinalResults: %s/%s", req.Championship, req.Category)

	scores, err := h.svc.GetFinalResults(ctx, req.Championship, req.Category)
	if err != nil {
		log.Printf("[HANDLER] Error getting final results: %v", err)
		return nil, err
	}

	return &pb.GetFinalResultsResponse{Gymnasts: scores}, nil
}

// GetGymnastDisplay returns the active gymnast's scores for a category.
func (h *Handler) GetGymnastDisplay(ctx context.Context, req *pb.GetGymnastDisplayRequest) (*pb.GetGymnastDisplayResponse, error) {
	log.Printf("[HANDLER] GetGymnastDisplay: %s/%s", req.Championship, req.Category)

	resp, err := h.svc.GetGymnastDisplay(ctx, req.Championship, req.Category)
	if err != nil {
		log.Printf("[HANDLER] Error getting gymnast display: %v", err)
		return nil, err
	}

	return resp, nil
}

// SetGymnastDisplay sets the active gymnast for display.
func (h *Handler) SetGymnastDisplay(ctx context.Context, req *pb.SetGymnastDisplayRequest) (*pb.SetGymnastDisplayResponse, error) {
	log.Printf("[HANDLER] SetGymnastDisplay: %s/%s/%s", req.Championship, req.Category, req.GymnastRut)

	if err := h.svc.SetGymnastDisplay(ctx, req.GymnastRut, req.Category, req.Championship, req.Banca); err != nil {
		log.Printf("[HANDLER] Error setting gymnast display: %v", err)
		return &pb.SetGymnastDisplayResponse{Ok: false}, err
	}

	return &pb.SetGymnastDisplayResponse{Ok: true}, nil
}

// GetActiveGymnast returns the active gymnast for a banca.
func (h *Handler) GetActiveGymnast(ctx context.Context, req *pb.GetActiveGymnastRequest) (*pb.GetActiveGymnastResponse, error) {
	log.Printf("[HANDLER] GetActiveGymnast: banca=%d", req.Banca)

	resp, err := h.svc.GetActiveGymnast(ctx, req.Banca)
	if err != nil {
		log.Printf("[HANDLER] Error getting active gymnast: %v", err)
		return nil, err
	}

	return resp, nil
}

// SetPublicGymnast marks a gymnast as public.
func (h *Handler) SetPublicGymnast(ctx context.Context, req *pb.SetPublicGymnastRequest) (*pb.SetPublicGymnastResponse, error) {
	log.Printf("[HANDLER] SetPublicGymnast: %s/%s/%s", req.Championship, req.Category, req.GymnastRut)

	updatedAt, err := h.svc.SetPublicGymnast(ctx, req.Championship, req.Category, req.GymnastRut)
	if err != nil {
		log.Printf("[HANDLER] Error setting public gymnast: %v", err)
		return &pb.SetPublicGymnastResponse{}, err
	}

	return &pb.SetPublicGymnastResponse{Ok: true, UpdatedAt: updatedAt}, nil
}

// SetPrivateGymnast marks a gymnast as private.
func (h *Handler) SetPrivateGymnast(ctx context.Context, req *pb.SetPrivateGymnastRequest) (*pb.SetPrivateGymnastResponse, error) {
	log.Printf("[HANDLER] SetPrivateGymnast: %s/%s/%s", req.Championship, req.Category, req.GymnastRut)

	updatedAt, err := h.svc.SetPrivateGymnast(ctx, req.Championship, req.Category, req.GymnastRut)
	if err != nil {
		log.Printf("[HANDLER] Error setting private gymnast: %v", err)
		return &pb.SetPrivateGymnastResponse{}, err
	}

	return &pb.SetPrivateGymnastResponse{Ok: true, UpdatedAt: updatedAt}, nil
}

// SetPublicAllGymnasts marks all gymnasts in a championship as public.
func (h *Handler) SetPublicAllGymnasts(ctx context.Context, req *pb.SetPublicAllGymnastsRequest) (*pb.SetPublicAllGymnastsResponse, error) {
	log.Printf("[HANDLER] SetPublicAllGymnasts: %s", req.Championship)

	affected, err := h.svc.SetPublicAllGymnasts(ctx, req.Championship)
	if err != nil {
		log.Printf("[HANDLER] Error setting all gymnasts public: %v", err)
		return &pb.SetPublicAllGymnastsResponse{Ok: false}, err
	}

	return &pb.SetPublicAllGymnastsResponse{Ok: true, Affected: affected}, nil
}

// GetPublicResults returns scores of public gymnasts (without A/E arrays).
func (h *Handler) GetPublicResults(ctx context.Context, req *pb.GetPublicResultsRequest) (*pb.GetPublicResultsResponse, error) {
	log.Printf("[HANDLER] GetPublicResults: %s/%s", req.Championship, req.Category)

	scores, err := h.svc.GetPublicResults(ctx, req.Championship, req.Category)
	if err != nil {
		log.Printf("[HANDLER] Error getting public results: %v", err)
		return nil, err
	}

	return &pb.GetPublicResultsResponse{Gymnasts: scores}, nil
}

// GetCategoryRanking returns gymnasts sorted by total descending.
func (h *Handler) GetCategoryRanking(ctx context.Context, req *pb.GetCategoryRankingRequest) (*pb.GetCategoryRankingResponse, error) {
	log.Printf("[HANDLER] GetCategoryRanking: %s/%s", req.Championship, req.Category)

	ranking, err := h.svc.GetCategoryRanking(ctx, req.Championship, req.Category)
	if err != nil {
		log.Printf("[HANDLER] Error getting category ranking: %v", err)
		return nil, err
	}

	return &pb.GetCategoryRankingResponse{Ranking: ranking}, nil
}

// Check implements grpc_health_v1.HealthServer.
func (h *Handler) Check(ctx context.Context, req *grpc_health_v1.HealthCheckRequest) (*grpc_health_v1.HealthCheckResponse, error) {
	log.Printf("[HEALTH] Check requested (service=%s)", req.Service)
	if err := h.svc.Health(ctx); err != nil {
		log.Printf("[HEALTH] MongoDB ping failed: %v", err)
		return &grpc_health_v1.HealthCheckResponse{
			Status: grpc_health_v1.HealthCheckResponse_NOT_SERVING,
		}, nil
	}
	return &grpc_health_v1.HealthCheckResponse{
		Status: grpc_health_v1.HealthCheckResponse_SERVING,
	}, nil
}

// Watch implements grpc_health_v1.HealthServer (no-op: health state is static per request).
func (h *Handler) Watch(req *grpc_health_v1.HealthCheckRequest, stream grpc_health_v1.Health_WatchServer) error {
	return nil
}
