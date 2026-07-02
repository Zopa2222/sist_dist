package integration

import (
	"github.com/prometheus/client_golang/prometheus"
	"github.com/prometheus/client_golang/prometheus/promauto"
)

var (
	kafkaConsumerRecords = promauto.NewCounterVec(prometheus.CounterOpts{
		Name: "kafka_consumer_records_total",
		Help: "Kafka records handled by the consumer.",
	}, []string{"topic", "status"})
	kafkaConsumerProcessing = promauto.NewHistogramVec(prometheus.HistogramOpts{
		Name:    "kafka_consumer_processing_seconds",
		Help:    "Kafka consumer processing latency.",
		Buckets: prometheus.DefBuckets,
	}, []string{"topic"})
	kafkaDLQRecords = promauto.NewCounterVec(prometheus.CounterOpts{
		Name: "kafka_dlq_records_total",
		Help: "Records written to a dead-letter topic.",
	}, []string{"source_topic"})
)
