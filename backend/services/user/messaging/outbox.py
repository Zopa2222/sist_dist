"""Build protobuf envelopes and persistable User outbox rows."""

from datetime import datetime, timezone
import uuid

from messaging import events_pb2
from models import OutboxEvent

USER_TOPIC = "gimnasia.user.events.v1"


def build_event(event_type, aggregate_id, payload, correlation_id=""):
    event_id = str(uuid.uuid4())
    envelope = events_pb2.EventEnvelope(
        event_id=event_id,
        event_type=event_type,
        schema_version=1,
        occurred_at=datetime.now(timezone.utc).isoformat(),
        producer="user-service",
        aggregate_type="user",
        aggregate_id=aggregate_id,
        correlation_id=correlation_id or event_id,
        payload=payload.SerializeToString(),
    )
    return OutboxEvent(
        event_id=event_id,
        topic=USER_TOPIC,
        event_key=aggregate_id,
        event_type=event_type,
        value=envelope.SerializeToString(),
    )

