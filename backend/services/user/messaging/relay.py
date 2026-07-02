"""Polling Transactional Outbox relay for User Service."""

import logging
import threading
import time
from datetime import datetime, timedelta, timezone

from confluent_kafka import Producer

from database import SessionLocal
from models import OutboxEvent
from metrics import (
    kafka_producer_records_total,
    outbox_oldest_event_age_seconds,
    outbox_pending_events,
    outbox_publish_failures_total,
)

log = logging.getLogger("user-service.kafka")


class OutboxRelay:
    def __init__(self, bootstrap_servers, interval_ms=500, batch_size=100):
        self.producer = Producer(
            {
                "bootstrap.servers": bootstrap_servers,
                "client.id": "user-service-outbox",
                "enable.idempotence": True,
                "acks": "all",
                "compression.type": "zstd",
            }
        )
        self.interval = interval_ms / 1000
        self.batch_size = batch_size
        self._stop = threading.Event()

    def run(self):
        log.info("Kafka outbox relay started")
        while not self._stop.is_set():
            try:
                published = self._publish_batch()
            except Exception:
                log.exception("User outbox relay iteration failed")
                published = 0
            if published == 0:
                self._stop.wait(self.interval)
        self.producer.flush(5)

    def stop(self):
        self._stop.set()

    def _publish_batch(self):
        session = SessionLocal()
        count = 0
        try:
            session.query(OutboxEvent).filter(
                OutboxEvent.published_at.is_not(None),
                OutboxEvent.published_at
                < datetime.now(timezone.utc) - timedelta(days=7),
            ).delete(synchronize_session=False)
            pending = (
                session.query(OutboxEvent)
                .filter(OutboxEvent.published_at.is_(None))
                .count()
            )
            outbox_pending_events.set(pending)
            oldest = (
                session.query(OutboxEvent)
                .filter(OutboxEvent.published_at.is_(None))
                .order_by(OutboxEvent.created_at.asc())
                .first()
            )
            if oldest is None:
                outbox_oldest_event_age_seconds.set(0)
            else:
                created = oldest.created_at
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
                outbox_oldest_event_age_seconds.set(
                    max(0, (datetime.now(timezone.utc) - created).total_seconds())
                )
            rows = (
                session.query(OutboxEvent)
                .filter(OutboxEvent.published_at.is_(None))
                .order_by(OutboxEvent.created_at.asc())
                .limit(self.batch_size)
                .with_for_update(skip_locked=True)
                .all()
            )
            for row in rows:
                outcome = {"error": None}
                delivered = threading.Event()

                def callback(error, _message):
                    outcome["error"] = error
                    delivered.set()

                self.producer.produce(
                    row.topic,
                    key=row.event_key.encode(),
                    value=row.value,
                    headers={
                        "event_id": row.event_id,
                        "event_type": row.event_type,
                    },
                    on_delivery=callback,
                )
                deadline = time.monotonic() + 10
                while not delivered.is_set() and time.monotonic() < deadline:
                    self.producer.poll(0.1)
                if not delivered.is_set() or outcome["error"] is not None:
                    row.attempts += 1
                    row.last_error = str(outcome["error"] or "delivery timeout")
                    kafka_producer_records_total.labels(
                        topic=row.topic, status="error"
                    ).inc()
                    outbox_publish_failures_total.inc()
                    session.commit()
                    return count
                row.published_at = datetime.now(timezone.utc)
                row.attempts += 1
                row.last_error = None
                kafka_producer_records_total.labels(
                    topic=row.topic, status="ok"
                ).inc()
                count += 1
            session.commit()
            return count
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
