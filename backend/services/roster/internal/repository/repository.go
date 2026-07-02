package repository

import (
	"context"
	"time"

	pb "roster-service/pb"
)

type Repository interface {
	// Campeonatos
	CreateChampionship(ctx context.Context, name, date string) (string, error)
	ImportRoster(ctx context.Context, req *pb.ImportRosterRequest) (*pb.ImportRosterResponse, error)
	GetActiveChampionship(ctx context.Context) (*pb.GetActiveChampionshipResponse, error)

	// Gimnastas
	CreateGymnast(ctx context.Context, gymnast *pb.CreateGymnastRequest) error
	UpdateGymnast(ctx context.Context, gymnast *pb.UpdateGymnastRequest) error
	DeleteGymnast(ctx context.Context, rut, championshipID string) error
	GetGymnastsByCategory(ctx context.Context, championshipID, category string) ([]*pb.Gymnast, error)
	GetCategoriesByChampionship(ctx context.Context, championshipID string) ([]string, error)

	// Jueces
	CreateJudge(ctx context.Context, judge *pb.CreateJudgeRequest) error
	UpdateJudge(ctx context.Context, judge *pb.UpdateJudgeRequest) error
	DeleteJudge(ctx context.Context, rut, championshipID string) error
	GetJudgeRoleByRut(ctx context.Context, rut, championshipID string) (string, int32, error)
	GetJudgeBanca(ctx context.Context, rut, championshipID string) (int32, error)
	GetJudgesByChampionship(ctx context.Context, championshipID string) ([]*pb.Judge, error)
	Ping(ctx context.Context) error
}

// RetryConfig define la configuración de reintentos
type RetryConfig struct {
	MaxRetries   int
	InitialDelay time.Duration
	MaxDelay     time.Duration
}

func DefaultRetryConfig() RetryConfig {
	return RetryConfig{
		MaxRetries:   3,
		InitialDelay: 100 * time.Millisecond,
		MaxDelay:     2 * time.Second,
	}
}
