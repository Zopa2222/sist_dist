package main

import (
	"context"
	"log"
	"net"

	pb "scoring-service/pb"

	"google.golang.org/grpc"
	"google.golang.org/grpc/reflection"
)

type server struct {
	pb.UnimplementedScoringServiceServer
}

// IMPLEMENTAS un método de tu proto
func (s *server) StoreScore(
	ctx context.Context,
	req *pb.StoreScoreRequest,
) (*pb.StoreScoreResponse, error) {

	log.Println("StoreScore llamado:", req)

	return &pb.StoreScoreResponse{
		Ok: true,
	}, nil
}

func main() {
	lis, err := net.Listen("tcp", ":50051")
	if err != nil {
		log.Fatalf("error: %v", err)
	}

	srv := grpc.NewServer()

	// 🔥 AQUÍ conectas tu implementación con gRPC
	pb.RegisterScoringServiceServer(srv, &server{})

	reflection.Register(srv)

	log.Println("Servidor corriendo en :50051")

	if err := srv.Serve(lis); err != nil {
		log.Fatalf("error: %v", err)
	}
}
