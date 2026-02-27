import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models.orm_base import Base
from app.models.orm import AuditLogEntry, DeferredNotification, NotificationHistory # Import to register models
from app.models.schemas import NotificationEvent, Channel, Decision, RuleConfig
from app.engine.classifier import PrioritizationEngine
from app.engine.worker import process_deferred_jobs
from app.models.orm import DeferredNotification, NotificationHistory
import time

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = SessionLocal()
    
    # Monkeypatch SessionLocal in worker.py to use our in-memory DB
    import app.engine.worker
    app.engine.worker.SessionLocal = SessionLocal
    
    yield session
    session.close()

@pytest.mark.asyncio
async def test_deferred_delivery_flow(db_session):
    engine = PrioritizationEngine(db=db_session)
    
    # 1. Force fatigue to get a LATER decision
    engine.rules_engine.config.fatigue_caps = {"hourly": 0}
    
    event = NotificationEvent(
        user_id="worker_user",
        event_type="alert",
        title="Urgent Alert",
        message="System down",
        channel=Channel.PUSH,
        source="integration_test",
        priority_hint=9 # Urgent enough for LATER instead of NEVER
    )
    
    res = await engine.process_event(event)
    assert res.decision == Decision.LATER
    
    # Verify it's in DB
    deferred = db_session.query(DeferredNotification).filter(DeferredNotification.user_id == "worker_user").first()
    assert deferred is not None
    assert deferred.is_processed is False
    
    # 2. Lift fatigue and run worker
    engine.rules_engine.config.fatigue_caps = {"hourly": 5}
    
    await process_deferred_jobs()
    
    # 3. Verify it was processed
    db_session.refresh(deferred)
    assert deferred.is_processed is True
    
    # Verify audit log shows it was sent Now during retry
    from app.models.orm import AuditLogEntry
    audit = db_session.query(AuditLogEntry).filter(
        AuditLogEntry.user_id == "worker_user",
        AuditLogEntry.decision == "Now"
    ).first()
    assert audit is not None
    assert "Worker retry" in audit.explanation
