package messaging

import (
	"github.com/prometheus/client_golang/prometheus"
	"github.com/prometheus/client_golang/prometheus/promauto"
)

var (
	kafkaProducerRecords = promauto.NewCounterVec(prometheus.CounterOpts{
		Name: "kafka_producer_records_total",
		Help: "Kafka records handled by the producer.",
	}, []string{"topic", "status"})
	outboxPending = promauto.NewGauge(prometheus.GaugeOpts{
		Name: "outbox_pending_events",
		Help: "Events waiting in the transactional outbox.",
	})
	outboxOldestAge = promauto.NewGauge(prometheus.GaugeOpts{
		Name: "outbox_oldest_event_age_seconds",
		Help: "Age of the oldest unpublished outbox event.",
	})
	outboxPublishFailures = promauto.NewCounter(prometheus.CounterOpts{
		Name: "outbox_publish_failures_total",
		Help: "Failed outbox publication attempts.",
	})
)
