package config

import (
	"log"
	"os"
	"strconv"
)

type Config struct {
	GRPCPort              string
	DBHost                string
	DBPort                string
	DBName                string
	MongoConnectTimeout   int
	MongoMaxRetries       int
	MongoRetryBackoffBase int
	LogLevel              string
}

func Load() *Config {
	cfg := &Config{
		GRPCPort:              mustEnv("PORT"),
		DBHost:                mustEnv("DB_HOST"),
		DBPort:                mustEnv("DB_PORT"),
		DBName:                mustEnv("DB_NAME"),
		MongoConnectTimeout:   mustEnvInt("MONGO_CONNECT_TIMEOUT"),
		MongoMaxRetries:       mustEnvInt("MONGO_MAX_RETRIES"),
		MongoRetryBackoffBase: mustEnvInt("MONGO_RETRY_BACKOFF_BASE"),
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

// mustEnv returns the value of an environment variable or exits if not set.
func mustEnv(key string) string {
	val := os.Getenv(key)
	if val == "" {
		log.Fatalf("Required environment variable %s is not set", key)
	}
	return val
}

// mustEnvInt returns the integer value of an environment variable or exits if not set or invalid.
func mustEnvInt(key string) int {
	val := os.Getenv(key)
	if val == "" {
		log.Fatalf("Required environment variable %s is not set", key)
	}
	i, err := strconv.Atoi(val)
	if err != nil {
		log.Fatalf("Environment variable %s must be an integer, got: %s", key, val)
	}
	return i
}

// getEnv returns the value of an environment variable or a default if not set.
func getEnv(key, defaultVal string) string {
	if val := os.Getenv(key); val != "" {
		return val
	}
	return defaultVal
}
