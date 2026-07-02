package handler

import (
	"context"
	"roster-service/internal/service"
	pb "roster-service/pb"

	"google.golang.org/grpc/health/grpc_health_v1"
)

type RosterHandler struct {
	pb.UnimplementedRosterServiceServer
	grpc_health_v1.UnimplementedHealthServer
	service service.Service
}

func NewRosterHandler(service service.Service) *RosterHandler {
	return &RosterHandler{
		service: service,
	}
}

func (h *RosterHandler) GetJudgeRoleByRut(ctx context.Context, req *pb.GetJudgeRoleByRutRequest) (*pb.GetJudgeRoleByRutResponse, error) {
	role, banca, err := h.service.GetJudgeRoleByRut(ctx, req.JudgeRut, req.ChampionshipId)
	if err != nil {
		return nil, err
	}
	return &pb.GetJudgeRoleByRutResponse{
		Rol:   role,
		Banca: banca,
	}, nil
}

func (h *RosterHandler) GetJudgeBanca(ctx context.Context, req *pb.GetJudgeBancaRequest) (*pb.GetJudgeBancaResponse, error) {
	banca, err := h.service.GetJudgeBanca(ctx, req.JudgeRut, req.ChampionshipId)
	if err != nil {
		return nil, err
	}
	return &pb.GetJudgeBancaResponse{
		Banca: banca,
	}, nil
}

func (h *RosterHandler) GetJudgesByChampionship(ctx context.Context, req *pb.GetJudgesByChampionshipRequest) (*pb.GetJudgesByChampionshipResponse, error) {
	judges, err := h.service.GetJudgesByChampionship(ctx, req.ChampionshipId)
	if err != nil {
		return nil, err
	}
	return &pb.GetJudgesByChampionshipResponse{
		Judges: judges,
	}, nil
}

func (h *RosterHandler) CreateChampionship(ctx context.Context, req *pb.CreateChampionshipRequest) (*pb.CreateChampionshipResponse, error) {
	id, err := h.service.CreateChampionship(ctx, req.Name, req.Date)
	if err != nil {
		return nil, err
	}
	return &pb.CreateChampionshipResponse{
		ChampionshipId: id,
	}, nil
}

func (h *RosterHandler) ImportRoster(ctx context.Context, req *pb.ImportRosterRequest) (*pb.ImportRosterResponse, error) {
	return h.service.ImportRoster(ctx, req)
}

func (h *RosterHandler) GetActiveChampionship(ctx context.Context, req *pb.GetActiveChampionshipRequest) (*pb.GetActiveChampionshipResponse, error) {
	return h.service.GetActiveChampionship(ctx)
}

func (h *RosterHandler) GetCategoriesByChampionship(ctx context.Context, req *pb.GetCategoriesByChampionshipRequest) (*pb.GetCategoriesByChampionshipResponse, error) {
	categories, err := h.service.GetCategoriesByChampionship(ctx, req.ChampionshipId)
	if err != nil {
		return nil, err
	}
	return &pb.GetCategoriesByChampionshipResponse{
		Categories: categories,
	}, nil
}

func (h *RosterHandler) GetGymnastsByCategory(ctx context.Context, req *pb.GetGymnastsByCategoryRequest) (*pb.GetGymnastsByCategoryResponse, error) {
	gymnasts, err := h.service.GetGymnastsByCategory(ctx, req.ChampionshipId, req.Category)
	if err != nil {
		return nil, err
	}
	return &pb.GetGymnastsByCategoryResponse{
		Gymnasts: gymnasts,
	}, nil
}

func (h *RosterHandler) CreateGymnast(ctx context.Context, req *pb.CreateGymnastRequest) (*pb.CreateGymnastResponse, error) {
	err := h.service.CreateGymnast(ctx, req)
	if err != nil {
		return nil, err
	}
	return &pb.CreateGymnastResponse{
		GymnastRut: req.GymnastRut,
	}, nil
}

func (h *RosterHandler) UpdateGymnast(ctx context.Context, req *pb.UpdateGymnastRequest) (*pb.UpdateGymnastResponse, error) {
	err := h.service.UpdateGymnast(ctx, req)
	if err != nil {
		return nil, err
	}
	return &pb.UpdateGymnastResponse{
		Ok: true,
	}, nil
}

func (h *RosterHandler) DeleteGymnast(ctx context.Context, req *pb.DeleteGymnastRequest) (*pb.DeleteGymnastResponse, error) {
	err := h.service.DeleteGymnast(ctx, req.GymnastRut, req.ChampionshipId)
	if err != nil {
		return nil, err
	}
	return &pb.DeleteGymnastResponse{
		Ok: true,
	}, nil
}

func (h *RosterHandler) CreateJudge(ctx context.Context, req *pb.CreateJudgeRequest) (*pb.CreateJudgeResponse, error) {
	err := h.service.CreateJudge(ctx, req)
	if err != nil {
		return nil, err
	}
	return &pb.CreateJudgeResponse{
		JudgeRut: req.Rut,
	}, nil
}

func (h *RosterHandler) UpdateJudge(ctx context.Context, req *pb.UpdateJudgeRequest) (*pb.UpdateJudgeResponse, error) {
	err := h.service.UpdateJudge(ctx, req)
	if err != nil {
		return nil, err
	}
	return &pb.UpdateJudgeResponse{
		Ok: true,
	}, nil
}

func (h *RosterHandler) DeleteJudge(ctx context.Context, req *pb.DeleteJudgeRequest) (*pb.DeleteJudgeResponse, error) {
	err := h.service.DeleteJudge(ctx, req.JudgeRut, req.ChampionshipId)
	if err != nil {
		return nil, err
	}
	return &pb.DeleteJudgeResponse{
		Ok: true,
	}, nil
}

// --- Health Check ---

func (h *RosterHandler) Check(ctx context.Context, req *grpc_health_v1.HealthCheckRequest) (*grpc_health_v1.HealthCheckResponse, error) {
	if err := h.service.Health(ctx); err != nil {
		return &grpc_health_v1.HealthCheckResponse{
			Status: grpc_health_v1.HealthCheckResponse_NOT_SERVING,
		}, nil
	}
	return &grpc_health_v1.HealthCheckResponse{
		Status: grpc_health_v1.HealthCheckResponse_SERVING,
	}, nil
}

func (h *RosterHandler) Watch(req *grpc_health_v1.HealthCheckRequest, stream grpc_health_v1.Health_WatchServer) error {
	return nil
}
