"""Idempotent Kafka consumer that builds the Results read model."""

import logging
import threading
import time
from datetime import datetime, timezone

from confluent_kafka import Consumer, KafkaError, Producer, TopicPartition
from google.protobuf.message import DecodeError
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from config import KAFKA_BOOTSTRAP_SERVERS
from messaging import events_pb2
from projection import database, ensure_indexes
from metrics import (
    inbox_duplicates_total,
    kafka_consumer_lag,
    kafka_consumer_processing_seconds,
    kafka_consumer_records_total,
    kafka_dlq_records_total,
    results_projection_age_seconds,
)

log = logging.getLogger("results-service.kafka")

ROSTER_TOPIC = "gimnasia.roster.events.v1"
SCORING_TOPIC = "gimnasia.scoring.events.v1"
CONSUMER_NAME = "results-projector-v1"


class ProjectionConsumer:
    def __init__(self):
        common = {
            "bootstrap.servers": KAFKA_BOOTSTRAP_SERVERS,
            "client.id": "results-projector",
        }
        self.consumer = Consumer(
            {
                **common,
                "group.id": CONSUMER_NAME,
                "enable.auto.commit": False,
                "auto.offset.reset": "earliest",
            }
        )
        self.producer = Producer(
            {
                **common,
                "enable.idempotence": True,
                "acks": "all",
                "compression.type": "zstd",
            }
        )
        self._stop = threading.Event()

    def run(self):
        ensure_indexes()
        self.consumer.subscribe([ROSTER_TOPIC, SCORING_TOPIC])
        log.info("Results Kafka projection consumer started")
        try:
            while not self._stop.is_set():
                message = self.consumer.poll(1.0)
                if message is None:
                    continue
                if message.error():
                    if message.error().code() != KafkaError._PARTITION_EOF:
                        log.error("Kafka consumer error: %s", message.error())
                    continue

                started = time.perf_counter()
                try:
                    outcome = self._process_with_retry(message)
                    if outcome == "duplicate":
                        inbox_duplicates_total.inc()
                    kafka_consumer_records_total.labels(
                        topic=message.topic(), status="ok"
                    ).inc()
                except Exception as exc:
                    kafka_consumer_records_total.labels(
                        topic=message.topic(), status="error"
                    ).inc()
                    log.exception(
                        "Projection failed topic=%s partition=%s offset=%s",
                        message.topic(),
                        message.partition(),
                        message.offset(),
                    )
                    if not self._send_dlq(message, exc):
                        continue
                finally:
                    kafka_consumer_processing_seconds.labels(
                        topic=message.topic()
                    ).observe(time.perf_counter() - started)
                self.consumer.commit(message=message, asynchronous=False)
                _, high = self.consumer.get_watermark_offsets(
                    TopicPartition(message.topic(), message.partition()),
                    cached=True,
                )
                kafka_consumer_lag.labels(
                    topic=message.topic(), partition=str(message.partition())
                ).set(max(0, high - message.offset() - 1))
        finally:
            self.consumer.close()
            self.producer.flush(5)

    def stop(self):
        self._stop.set()

    def _process_with_retry(self, message):
        last_error = None
        for attempt in range(3):
            try:
                return self._process(message)
            except (DecodeError, ValueError):
                raise
            except Exception as exc:
                last_error = exc
                time.sleep(0.1 * (2**attempt))
        raise last_error

    def _process(self, message):
        envelope = events_pb2.EventEnvelope()
        envelope.ParseFromString(message.value())
        if not envelope.event_id:
            raise ValueError("event_id is required")
        try:
            occurred = datetime.fromisoformat(
                envelope.occurred_at.replace("Z", "+00:00")
            )
            results_projection_age_seconds.labels(topic=message.topic()).set(
                max(0, (datetime.now(timezone.utc) - occurred).total_seconds())
            )
        except ValueError:
            pass

        db = database()
        mongo_client = db.client

        def transaction(session):
            if db.processed_events.find_one(
                {"consumer": CONSUMER_NAME, "event_id": envelope.event_id},
                session=session,
            ):
                return "duplicate"

            now = datetime.now(timezone.utc)
            event_type = envelope.event_type

            if event_type == "gimnasia.roster.championship-created":
                payload = events_pb2.ChampionshipCreated()
                payload.ParseFromString(envelope.payload)
                db.championships.update_one(
                    {"championship_id": payload.championship_id},
                    {
                        "$set": {
                            "name": payload.name,
                            "date": payload.date,
                            "updated_at": now,
                        }
                    },
                    upsert=True,
                    session=session,
                )
            elif event_type == "gimnasia.roster.gymnast-upserted":
                payload = events_pb2.GymnastUpserted()
                payload.ParseFromString(envelope.payload)
                db.result_projection.update_one(
                    {
                        "championship_id": payload.championship_id,
                        "category": payload.category,
                        "gymnast_rut": payload.gymnast_rut,
                    },
                    {
                        "$set": {
                            "name": payload.gymnast_name,
                            "club": payload.club,
                            "order": payload.order,
                            "roster_updated_at": now,
                        },
                        "$setOnInsert": {
                            "db": 0.0,
                            "da": 0.0,
                            "a": [],
                            "e": [],
                            "desc": 0.0,
                            "total": 0.0,
                            "is_public": False,
                        },
                    },
                    upsert=True,
                    session=session,
                )
            elif event_type == "gimnasia.roster.gymnast-removed":
                payload = events_pb2.GymnastRemoved()
                payload.ParseFromString(envelope.payload)
                db.result_projection.delete_many(
                    {
                        "championship_id": payload.championship_id,
                        "gymnast_rut": payload.gymnast_rut,
                    },
                    session=session,
                )
            elif event_type == "gimnasia.roster.roster-import-completed":
                payload = events_pb2.RosterImportCompleted()
                payload.ParseFromString(envelope.payload)
                db.import_status.update_one(
                    {"import_id": payload.import_id},
                    {
                        "$set": {
                            "championship_id": payload.championship_id,
                            "imported": payload.imported,
                            "completed_at": now,
                        }
                    },
                    upsert=True,
                    session=session,
                )
            elif event_type in {
                "gimnasia.roster.judge-assignment-changed",
                "gimnasia.roster.judge-assignment-removed",
            }:
                pass
            elif event_type == "gimnasia.scoring.scorecard-updated":
                payload = events_pb2.ScorecardUpdated()
                payload.ParseFromString(envelope.payload)
                db.result_projection.update_one(
                    {
                        "championship_id": payload.championship_id,
                        "category": payload.category,
                        "gymnast_rut": payload.gymnast_rut,
                    },
                    {
                        "$set": {
                            "db": payload.db,
                            "da": payload.da,
                            "a": list(payload.a),
                            "e": list(payload.e),
                            "desc": payload.deduction,
                            "total": payload.total,
                            "score_updated_at": now,
                        }
                    },
                    upsert=True,
                    session=session,
                )
            elif event_type == "gimnasia.scoring.active-gymnast-changed":
                payload = events_pb2.ActiveGymnastChanged()
                payload.ParseFromString(envelope.payload)
                db.active_gymnasts.update_one(
                    {
                        "championship_id": payload.championship_id,
                        "banca": payload.banca,
                    },
                    {
                        "$set": {
                            "category": payload.category,
                            "gymnast_rut": payload.gymnast_rut,
                            "updated_at": now,
                        }
                    },
                    upsert=True,
                    session=session,
                )
            elif event_type == "gimnasia.scoring.result-visibility-changed":
                payload = events_pb2.ResultVisibilityChanged()
                payload.ParseFromString(envelope.payload)
                db.result_projection.update_one(
                    {
                        "championship_id": payload.championship_id,
                        "category": payload.category,
                        "gymnast_rut": payload.gymnast_rut,
                    },
                    {
                        "$set": {
                            "is_public": payload.is_public,
                            "visibility_updated_at": now,
                        }
                    },
                    upsert=True,
                    session=session,
                )
            else:
                raise ValueError(f"unsupported event type {event_type!r}")

            db.processed_events.insert_one(
                {
                    "consumer": CONSUMER_NAME,
                    "event_id": envelope.event_id,
                    "event_type": event_type,
                    "processed_at": now,
                },
                session=session,
            )
            db.projection_status.find_one_and_update(
                {"stream": message.topic()},
                {
                    "$set": {
                        "partition": message.partition(),
                        "offset": message.offset(),
                        "event_occurred_at": envelope.occurred_at,
                        "updated_at": now,
                    }
                },
                upsert=True,
                return_document=ReturnDocument.AFTER,
                session=session,
            )
            return "processed"

        try:
            with mongo_client.start_session() as session:
                return session.with_transaction(transaction)
        except DuplicateKeyError:
            # Another consumer instance committed the same event first.
            return "duplicate"

    def _send_dlq(self, message, exc):
        delivered = threading.Event()
        outcome = {"error": None}

        def callback(error, _message):
            outcome["error"] = error
            delivered.set()

        headers = list(message.headers() or [])
        headers.extend(
            [
                ("source_topic", message.topic().encode()),
                ("source_partition", str(message.partition()).encode()),
                ("source_offset", str(message.offset()).encode()),
                ("error", str(exc).encode()[:1000]),
            ]
        )
        self.producer.produce(
            message.topic() + ".dlq",
            key=message.key(),
            value=message.value(),
            headers=headers,
            on_delivery=callback,
        )
        deadline = time.monotonic() + 10
        while not delivered.is_set() and time.monotonic() < deadline:
            self.producer.poll(0.1)
        success = delivered.is_set() and outcome["error"] is None
        if success:
            kafka_dlq_records_total.labels(source_topic=message.topic()).inc()
        return success
