package model

// GymnastDocument represents a gymnast's score document in the championship/category collection.
type GymnastDocument struct {
	GymnastRut string    `bson:"gymnast_rut"`
	DB         *float64  `bson:"db"`
	DA         *float64  `bson:"da"`
	A          []float64 `bson:"a"`
	E          []float64 `bson:"e"`
	Descuento  *float64  `bson:"desc"`
	Total      *float64  `bson:"total"`
	IsPublic   bool      `bson:"is_public"`
}

// GymnastActive represents the active gymnast in global_db.gimnasta_activa.
type GymnastActive struct {
	Rut          string `bson:"rut"`
	Championship string `bson:"championship"`
	Category     string `bson:"category"`
	Banca        int32  `bson:"banca"`
	UpdatedAt    string `bson:"updated_at"`
}

// PublicGymnast tracks public visibility in scoring_db.public_gymnasts.
type PublicGymnast struct {
	Championship string `bson:"championship"`
	Category     string `bson:"category"`
	Rut          string `bson:"rut"`
	IsPublic     bool   `bson:"is_public"`
	UpdatedAt    string `bson:"updated_at"`
}
