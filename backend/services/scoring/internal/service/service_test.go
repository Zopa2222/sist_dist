package service

import (
	"math"
	"testing"
)

func TestComputeFinalTotal(t *testing.T) {
	tests := []struct {
		name              string
		db, da, deduction float64
		a, e              []float64
		want              float64
	}{
		{
			name: "two artistic and execution judges",
			db:   9.5, da: 8.0, deduction: 0.5,
			a: []float64{3.2, 3.5}, e: []float64{3.0, 3.3},
			want: 30.5,
		},
		{
			name: "four judges discards extremes",
			db:   7, da: 7.5,
			a: []float64{2, 3, 4, 9}, e: []float64{1, 2, 3, 8},
			want: 28.5,
		},
		{
			name: "empty panels preserve ten point areas",
			want: 20,
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			got := computeFinalTotal(
				tt.db, tt.da, tt.a, tt.e, tt.deduction, len(tt.a), len(tt.e),
			)
			if math.Abs(got-tt.want) > 0.000001 {
				t.Fatalf("computeFinalTotal()=%v, want %v", got, tt.want)
			}
		})
	}
}
