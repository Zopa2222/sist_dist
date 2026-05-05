package config

import (
	"log"
	"os"
	"strconv"
)

type Config struct {
	GRPCPort             string
	DBHost               string
	DBPort               string
	DBName               string
	MongoConnectTimeout  int // seconds
	MongoMaxRetries      int
	MongoRetryBackoffBase int // milliseconds
	LogLevel             string
}

func Load() *Config {
	cfg := &Config{
		GRPCPort:              getEnv("PORT", "8003"),
		DBHost:                getEnv("DB_HOST", "scoring-db"),
		DBPort:                getEnv("DB_PORT", "27017"),
		DBName:                getEnv("DB_NAME", "scoring_db"),
		MongoConnectTimeout:   getEnvInt("MONGO_CONNECT_TIMEOUT", 10),
		MongoMaxRetries:       getEnvInt("MONGO_MAX_RETRIES", 3),
		MongoRetryBackoffBase: getEnvInt("MONGO_RETRY_BACKOFF_BASE", 100),
		LogLevel:              getEnv("LOG_LEVEL", "info"),
	}

	log.Printf("Config loaded: port=%s db=%s:%s/%s retries=%d backoff=%dms",
		cfg.GRPCPort, cfg.DBHost, cfg.DBPort, cfg.DBName,
		cfg.MongoMaxRetries, cfg.MongoRetryBackoffBase)

	return cfg
}

func (c *Config) MongoURI() string {
	return "mongodb://" + c.DBHost + ":" + c.DBPort
}

func getEnv(key, defaultVal string) string {
	if val := os.Getenv(key); val != "" {
		return val
	}
	return defaultVal
}

func getEnvInt(key string, defaultVal int) int {
	if val := os.Getenv(key); val != "" {
		if i, err := strconv.Atoi(val); err == nil {
			return i
		}
	}
	return defaultVal
}
