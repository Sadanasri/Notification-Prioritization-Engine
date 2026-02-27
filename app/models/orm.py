from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, JSON, ForeignKey
from sqlalchemy.orm import relationship
from .orm_base import Base # We'll split Base into its own file to avoid circular imports
import datetime

class AuditLogEntry(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, index=True)
    event_type = Column(String)
    channel = Column(String)
    decision = Column(String)
    explanation = Column(String)
    priority = Column(Integer, nullable=True)
    ai_score = Column(Float, nullable=True)
    rule_triggered = Column(String, nullable=True)
    fatigue_triggered = Column(Boolean, default=False)
    duplicate_detected = Column(Boolean, default=False)
    timestamp = Column(DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None))
    payload = Column(JSON, nullable=True)

class DeferredNotification(Base):
    __tablename__ = "deferred_notifications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, index=True)
    event_type = Column(String)
    title = Column(String)
    message = Column(String)
    channel = Column(String)
    priority_hint = Column(Integer, nullable=True)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None))
    expires_at = Column(DateTime, nullable=True)
    is_processed = Column(Boolean, default=False)

class NotificationHistory(Base):
    """Used for fatigue tracking."""
    __tablename__ = "notification_history"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, index=True)
    channel = Column(String)
    timestamp = Column(DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None))
