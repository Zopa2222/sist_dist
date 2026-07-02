package service

import (
	"context"
	"roster-service/internal/repository"
	pb "roster-service/pb"
)

type Service interface {
	CreateChampionship(ctx context.Context, name, date string) (string, error)
	ImportRoster(ctx context.Context, req *pb.ImportRosterRequest) (*pb.ImportRosterResponse, error)
	GetActiveChampionship(ctx context.Context) (*pb.GetActiveChampionshipResponse, error)
	GetCategoriesByChampionship(ctx context.Context, championshipID string) ([]string, error)

	CreateGymnast(ctx context.Context, req *pb.CreateGymnastRequest) error
	UpdateGymnast(ctx context.Context, req *pb.UpdateGymnastRequest) error
	DeleteGymnast(ctx context.Context, rut, championshipID string) error
	GetGymnastsByCategory(ctx context.Context, championshipID, category string) ([]*pb.Gymnast, error)

	CreateJudge(ctx context.Context, req *pb.CreateJudgeRequest) error
	UpdateJudge(ctx context.Context, req *pb.UpdateJudgeRequest) error
	DeleteJudge(ctx context.Context, rut, championshipID string) error
	GetJudgeRoleByRut(ctx context.Context, rut, championshipID string) (string, int32, error)
	GetJudgeBanca(ctx context.Context, rut, championshipID string) (int32, error)
	GetJudgesByChampionship(ctx context.Context, championshipID string) ([]*pb.Judge, error)
	Health(ctx context.Context) error
}

type rosterService struct {
	repo repository.Repository
}

func NewRosterService(repo repository.Repository) Service {
	return &rosterService{
		repo: repo,
	}
}

func (s *rosterService) CreateChampionship(ctx context.Context, name, date string) (string, error) {
	return s.repo.CreateChampionship(ctx, name, date)
}

func (s *rosterService) ImportRoster(ctx context.Context, req *pb.ImportRosterRequest) (*pb.ImportRosterResponse, error) {
	return s.repo.ImportRoster(ctx, req)
}

func (s *rosterService) GetActiveChampionship(ctx context.Context) (*pb.GetActiveChampionshipResponse, error) {
	return s.repo.GetActiveChampionship(ctx)
}

func (s *rosterService) GetCategoriesByChampionship(ctx context.Context, championshipID string) ([]string, error) {
	return s.repo.GetCategoriesByChampionship(ctx, championshipID)
}

func (s *rosterService) CreateGymnast(ctx context.Context, req *pb.CreateGymnastRequest) error {
	return s.repo.CreateGymnast(ctx, req)
}

func (s *rosterService) UpdateGymnast(ctx context.Context, req *pb.UpdateGymnastRequest) error {
	return s.repo.UpdateGymnast(ctx, req)
}

func (s *rosterService) DeleteGymnast(ctx context.Context, rut, championshipID string) error {
	return s.repo.DeleteGymnast(ctx, rut, championshipID)
}

func (s *rosterService) GetGymnastsByCategory(ctx context.Context, championshipID, category string) ([]*pb.Gymnast, error) {
	return s.repo.GetGymnastsByCategory(ctx, championshipID, category)
}

func (s *rosterService) CreateJudge(ctx context.Context, req *pb.CreateJudgeRequest) error {
	return s.repo.CreateJudge(ctx, req)
}

func (s *rosterService) UpdateJudge(ctx context.Context, req *pb.UpdateJudgeRequest) error {
	return s.repo.UpdateJudge(ctx, req)
}

func (s *rosterService) DeleteJudge(ctx context.Context, rut, championshipID string) error {
	return s.repo.DeleteJudge(ctx, rut, championshipID)
}

func (s *rosterService) GetJudgeRoleByRut(ctx context.Context, rut, championshipID string) (string, int32, error) {
	return s.repo.GetJudgeRoleByRut(ctx, rut, championshipID)
}

func (s *rosterService) GetJudgeBanca(ctx context.Context, rut, championshipID string) (int32, error) {
	return s.repo.GetJudgeBanca(ctx, rut, championshipID)
}

func (s *rosterService) GetJudgesByChampionship(ctx context.Context, championshipID string) ([]*pb.Judge, error) {
	return s.repo.GetJudgesByChampionship(ctx, championshipID)
}

func (s *rosterService) Health(ctx context.Context) error {
	return s.repo.Ping(ctx)
}
