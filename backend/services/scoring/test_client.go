//go:build ignore

package main

import (
	"context"
	"fmt"
	"log"
	"time"

	pb "scoring-service/pb"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
)

func main() {
	conn, err := grpc.Dial("localhost:8003", grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		log.Fatalf("No se pudo conectar: %v", err)
	}
	defer conn.Close()

	client := pb.NewScoringClient(conn)
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	// ── TEST 1: InitializeChampionship ──
	fmt.Println("=== TEST 1: InitializeChampionship ===")
	resp1, err := client.InitializeChampionship(ctx, &pb.InitializeChampionshipRequest{
		Championship: "test_zona_norte_2026",
		Date:         "2026-05-04",
		Categories: []*pb.CategoryInput{
			{
				Category: "PEQUE_ML1",
				Gymnasts: []*pb.GymnastDetail{
					{GymnastRut: "11111111-1", Name: "Ana López", Club: "Club Estrella", Order: 1},
					{GymnastRut: "22222222-2", Name: "María Torres", Club: "Club Luna", Order: 2},
				},
			},
			{
				Category: "JUVENIL_ML2",
				Gymnasts: []*pb.GymnastDetail{
					{GymnastRut: "33333333-3", Name: "Carolina Silva", Club: "Club Sol", Order: 1},
				},
			},
		},
	})
	if err != nil {
		log.Fatalf("Error InitializeChampionship: %v", err)
	}
	fmt.Printf("✅ Championship inicializado: ok=%v\n\n", resp1.Ok)

	// ── TEST 2: StoreScore (DB) ──
	fmt.Println("=== TEST 2: StoreScore DB ===")
	resp2, err := client.StoreScore(ctx, &pb.StoreScoreRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
		GymnastRut:   "11111111-1",
		Role:         "db",
		Puntaje:      5.5,
	})
	if err != nil {
		log.Fatalf("Error StoreScore DB: %v", err)
	}
	fmt.Printf("✅ DB guardado: ok=%v, total=%v\n\n", resp2.Ok, resp2.ScoreSummary.GetTotal())

	// ── TEST 3: StoreScore (DA) ──
	fmt.Println("=== TEST 3: StoreScore DA ===")
	resp3, err := client.StoreScore(ctx, &pb.StoreScoreRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
		GymnastRut:   "11111111-1",
		Role:         "da",
		Puntaje:      4.8,
	})
	if err != nil {
		log.Fatalf("Error StoreScore DA: %v", err)
	}
	fmt.Printf("✅ DA guardado: ok=%v, total=%v\n\n", resp3.Ok, resp3.ScoreSummary.GetTotal())

	// ── TEST 4: StoreScore (A - 2 judges) ──
	fmt.Println("=== TEST 4: StoreScore A (2 judges) ===")
	_, _ = client.StoreScore(ctx, &pb.StoreScoreRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
		GymnastRut:   "11111111-1",
		Role:         "a",
		Puntaje:      2.0,
	})
	resp4b, _ := client.StoreScore(ctx, &pb.StoreScoreRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
		GymnastRut:   "11111111-1",
		Role:         "a",
		Puntaje:      2.4,
	})
	fmt.Printf("✅ A guardado (2 notas): total=%v\n\n", resp4b.ScoreSummary.GetTotal())

	// ── TEST 5: StoreScore (E - 2 judges) ──
	fmt.Println("=== TEST 5: StoreScore E (2 judges) ===")
	_, _ = client.StoreScore(ctx, &pb.StoreScoreRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
		GymnastRut:   "11111111-1",
		Role:         "e",
		Puntaje:      1.5,
	})
	resp5b, _ := client.StoreScore(ctx, &pb.StoreScoreRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
		GymnastRut:   "11111111-1",
		Role:         "e",
		Puntaje:      1.9,
	})
	fmt.Printf("✅ E guardado (2 notas): total=%v\n\n", resp5b.ScoreSummary.GetTotal())

	// ── TEST 6: StoreScore (Descuento) ──
	fmt.Println("=== TEST 6: StoreScore Descuento ===")
	resp6, err := client.StoreScore(ctx, &pb.StoreScoreRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
		GymnastRut:   "11111111-1",
		Role:         "desc",
		Puntaje:      0.3,
	})
	if err != nil {
		log.Fatalf("Error StoreScore Desc: %v", err)
	}
	fmt.Printf("✅ Descuento guardado: ok=%v, total=%v\n\n", resp6.Ok, resp6.ScoreSummary.GetTotal())

	// ── TEST 7: GetFinalResults ──
	fmt.Println("=== TEST 7: GetFinalResults ===")
	resp7, err := client.GetFinalResults(ctx, &pb.GetFinalResultsRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
	})
	if err != nil {
		log.Fatalf("Error GetFinalResults: %v", err)
	}
	fmt.Printf("✅ Resultados finales: %d gimnastas\n", len(resp7.Gymnasts))
	for _, g := range resp7.Gymnasts {
		fmt.Printf("   - %s (%s): DB=%.1f DA=%.1f A=%v E=%v Desc=%.1f Total=%.2f\n",
			g.Name, g.GymnastRut, g.Db, g.Da, g.A, g.E, g.Descuento, g.Total)
	}
	fmt.Println()

	// ── TEST 8: GetCategoryRanking ──
	fmt.Println("=== TEST 8: GetCategoryRanking ===")
	resp8, err := client.GetCategoryRanking(ctx, &pb.GetCategoryRankingRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
	})
	if err != nil {
		log.Fatalf("Error GetCategoryRanking: %v", err)
	}
	fmt.Printf("✅ Ranking: %d posiciones\n", len(resp8.Ranking))
	for _, r := range resp8.Ranking {
		fmt.Printf("   #%d - %s (%s): Total=%.2f\n", r.Position, r.Name, r.Club, r.Total)
	}
	fmt.Println()

	// ── TEST 9: SetGymnastDisplay + GetGymnastDisplay ──
	fmt.Println("=== TEST 9: SetGymnastDisplay + GetGymnastDisplay ===")
	client.SetGymnastDisplay(ctx, &pb.SetGymnastDisplayRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
		GymnastRut:   "11111111-1",
		Banca:        1,
	})
	resp9, _ := client.GetGymnastDisplay(ctx, &pb.GetGymnastDisplayRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
	})
	fmt.Printf("✅ Gymnast en display: %s (%s) Total=%.2f\n\n", resp9.Name, resp9.GymnastRut, resp9.Total)

	// ── TEST 10: SetPublicGymnast + GetPublicResults ──
	fmt.Println("=== TEST 10: SetPublicGymnast + GetPublicResults ===")
	client.SetPublicGymnast(ctx, &pb.SetPublicGymnastRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
		GymnastRut:   "11111111-1",
	})
	resp10, _ := client.GetPublicResults(ctx, &pb.GetPublicResultsRequest{
		Championship: "test_zona_norte_2026",
		Category:     "PEQUE_ML1",
	})
	fmt.Printf("✅ Resultados públicos: %d gimnastas\n", len(resp10.Gymnasts))
	for _, g := range resp10.Gymnasts {
		fmt.Printf("   - %s: DB=%.1f DA=%.1f Desc=%.1f Total=%.2f (sin A/E)\n",
			g.Name, g.Db, g.Da, g.Descuento, g.Total)
	}
	fmt.Println()

	// ── Verificación de cálculo ──
	fmt.Println("=== VERIFICACIÓN DE CÁLCULO ===")
	fmt.Println("Fórmula: DB + DA + (10 - Prom_A) + (10 - Prom_E) - Desc")
	fmt.Println("DB=5.5, DA=4.8, A=[2.0, 2.4]→Prom=2.2→(10-2.2)=7.8, E=[1.5, 1.9]→Prom=1.7→(10-1.7)=8.3, Desc=0.3")
	fmt.Println("Total esperado: 5.5 + 4.8 + 7.8 + 8.3 - 0.3 = 26.1")
	if len(resp7.Gymnasts) > 0 {
		fmt.Printf("Total obtenido: %.2f\n", resp7.Gymnasts[0].Total)
		if resp7.Gymnasts[0].Total == 26.1 {
			fmt.Println("✅ CÁLCULO CORRECTO")
		} else {
			fmt.Printf("⚠️ Diferencia: esperado 26.1, obtenido %.2f\n", resp7.Gymnasts[0].Total)
		}
	}

	fmt.Println("\n🎉 TODOS LOS TESTS COMPLETADOS")
}
