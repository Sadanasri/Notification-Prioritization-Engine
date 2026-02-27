import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models.orm_base import Base
from app.models.schemas import NotificationEvent, Channel, Decision, RuleConfig
from app.engine.deduplicator import Deduplicator
from app.engine.fatigue_manager import FatigueManager
from app.engine.classifier import PrioritizationEngine

# Setup in-memory DB for tests
@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = SessionLocal()
    yield session
    session.close()

def test_exact_deduplication():
    deduper = Deduplicator()
    event = NotificationEvent(
        user_id="user1",
        event_type="alert",
        title="Test",
        message="Message",
        source="unit_test",
        channel=Channel.PUSH
    )
    
    is_dup, _ = deduper.is_duplicate(event)
    assert is_dup is False
    
    is_dup, _ = deduper.is_duplicate(event)
    assert is_dup is True

def test_near_deduplication():
    deduper = Deduplicator(fuzzy_threshold=80)
    event1 = NotificationEvent(
        user_id="user1",
        event_type="alert",
        title="Server Down",
        message="Server A is down",
        source="monitoring",
        channel=Channel.PUSH
    )
    event2 = NotificationEvent(
        user_id="user1",
        event_type="alert",
        title="Server Down",
        message="Server B is down",
        source="monitoring",
        channel=Channel.PUSH
    )
    
    deduper.is_duplicate(event1)
    is_dup, reason = deduper.is_duplicate(event2)
    assert is_dup is True
    assert "Near-duplicate" in reason

@pytest.mark.asyncio
async def test_fatigue_manager(db_session):
    fm = FatigueManager(db=db_session, hourly_cap=2, cooldown_seconds=10)
    config = RuleConfig(fatigue_caps={"hourly": 2})
    event = NotificationEvent(
        user_id="user1",
        event_type="alert",
        title="T1",
        message="M1",
        source="test",
        channel=Channel.PUSH
    )
    
    # 1st send
    is_f, _ = fm.is_fatigued(event, config)
    assert is_f is False
    fm.record_sent("user1", Channel.PUSH.value)
    
    # 2nd send (Trigger cooldown)
    is_f, _ = fm.is_fatigued(event, config)
    assert is_f is True

@pytest.mark.asyncio
async def test_priority_and_ai_score(db_session):
    engine = PrioritizationEngine(db=db_session)
    # Force fatigue by setting cap to 0
    engine.rules_engine.config.fatigue_caps = {"hourly": 0}
    
    # Low priority and low AI score -> Never
    low_event = NotificationEvent(
        user_id="user1",
        event_type="promo",
        title="Sale",
        message="Buy now",
        source="marketing",
        channel=Channel.EMAIL,
        priority_hint=2
    )
    res = await engine.process_event(low_event)
    assert res.decision == Decision.NEVER
    assert res.ai_score is not None
    assert res.priority == 2
    
    # High priority -> Later
    high_event = NotificationEvent(
        user_id="user1",
        event_type="alert",
        title="Urgent",
        message="Security breach",
        source="security",
        channel=Channel.SMS,
        priority_hint=9
    )
    res = await engine.process_event(high_event)
    assert res.decision == Decision.LATER
    assert res.ai_score >= 0.8  # 'Urgent' should boost score
    assert res.fatigue_triggered is True

@pytest.mark.asyncio
async def test_deferred_queue(db_session):
    engine = PrioritizationEngine(db=db_session)
    engine.rules_engine.config.fatigue_caps = {"hourly": 0}
    
    high_event = NotificationEvent(
        user_id="user1",
        event_type="alert",
        title="Urgent Notification",
        message="System check required",
        channel=Channel.PUSH,
        source="automated_test",
        priority_hint=9
    )
    
    await engine.process_event(high_event)
    deferred = engine.deferred_queue.get_all()
    assert len(deferred) == 1
    assert deferred[0].user_id == "user1"

@pytest.mark.asyncio
async def test_persistence_audit(db_session):
    from app.models.orm import AuditLogEntry
    engine = PrioritizationEngine(db=db_session)
    event = NotificationEvent(
        user_id="persist_user",
        event_type="alert",
        title="Test Persistence",
        message="Auditing check",
        channel=Channel.PUSH,
        source="test"
    )
    
    await engine.process_event(event)
    
    # Check if audit log was persisted
    audit = db_session.query(AuditLogEntry).filter(AuditLogEntry.user_id == "persist_user").first()
    assert audit is not None
    assert audit.decision == "Now"
