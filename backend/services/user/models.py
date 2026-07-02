from sqlalchemy import Boolean, Column, DateTime, Integer, LargeBinary, String, Text
from datetime import datetime, timezone

from database import Base


class User(Base):
    __tablename__ = "users"

    rutJuez = Column(String(32), primary_key=True)
    nombreJuez = Column(String(255), nullable=False)
    brevet = Column(String(64), nullable=False, default="")
    status = Column(Boolean, nullable=False, default=True)
    username = Column(String(255), nullable=False, unique=True, index=True)
    password = Column(String(255), nullable=False)


class OutboxEvent(Base):
    __tablename__ = "outbox_events"

    event_id = Column(String(36), primary_key=True)
    topic = Column(String(255), nullable=False, index=True)
    event_key = Column(String(255), nullable=False)
    event_type = Column(String(255), nullable=False)
    value = Column(LargeBinary, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )
    published_at = Column(DateTime(timezone=True), nullable=True, index=True)
    attempts = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
