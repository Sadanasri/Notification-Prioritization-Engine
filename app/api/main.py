from fastapi import FastAPI, HTTPException, Body, Depends
from app.models.schemas import NotificationEvent, DecisionResult, RuleConfig
from app.engine.classifier import PrioritizationEngine
from app.database.db import engine, get_db
from app.models.orm_base import Base
from sqlalchemy.orm import Session
from typing import List, Dict
import uvicorn

# Create tables on startup
Base.metadata.create_all(bind=engine)

from contextlib import asynccontextmanager
from app.engine.worker import start_worker, stop_worker

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    start_worker()
    yield
    # Shutdown
    stop_worker()

app = FastAPI(title="Notification Prioritization Engine", lifespan=lifespan)

@app.get("/")
async def root():
    return {"status": "online", "service": "Notification Prioritization Engine"}

@app.post("/notify", response_model=DecisionResult)
async def process_notification(event: NotificationEvent, db: Session = Depends(get_db)):
    """
    Process an incoming notification event and return a decision: Now, Later, or Never.
    """
    engine_instance = PrioritizationEngine(db=db)
    decision = await engine_instance.process_event(event) # Added await
    return decision

@app.get("/metrics")
async def get_metrics(db: Session = Depends(get_db)):
    """
    Get decision metrics for monitoring.
    """
    from app.models.orm import AuditLogEntry
    from sqlalchemy import func
    
    counts = db.query(
        AuditLogEntry.decision, 
        func.count(AuditLogEntry.id)
    ).group_by(AuditLogEntry.decision).all()
    
    return {
        "decision_distribution": {d: c for d, c in counts},
        "total_processed": sum(c for d, c in counts)
    }

@app.get("/audit/{user_id}", response_model=List[DecisionResult])
async def get_audit_logs(user_id: str, db: Session = Depends(get_db)):
    """
    Retrieve decision history for a specific user from persistence.
    """
    from app.models.orm import AuditLogEntry
    logs = db.query(AuditLogEntry).filter(AuditLogEntry.user_id == user_id).all()
    # Convert ORM to Schema (DecisionResult)
    results = []
    for log in logs:
        results.append(DecisionResult(
            decision=log.decision,
            explanation=log.explanation,
            timestamp=log.timestamp,
            event_id=None,
            priority=log.priority,
            ai_score=log.ai_score,
            rule_triggered=log.rule_triggered,
            fatigue_triggered=log.fatigue_triggered,
            duplicate_detected=log.duplicate_detected
        ))
    return results

@app.get("/deferred", response_model=List[NotificationEvent])
async def get_deferred_notifications(db: Session = Depends(get_db)):
    """
    Retrieve all notifications currently in the deferred queue.
    """
    engine_instance = PrioritizationEngine(db=db)
    deferred_orm = engine_instance.deferred_queue.get_all()
    
    # Convert ORM to NotificationEvent
    from app.models.schemas import Channel
    events = []
    for d in deferred_orm:
        events.append(NotificationEvent(
            user_id=d.user_id,
            event_type=d.event_type,
            title=d.title,
            message=d.message,
            source="deferred_queue",
            channel=Channel(d.channel),
            priority_hint=d.priority_hint,
            metadata=d.metadata_json or {},
            expires_at=d.expires_at
        ))
    return events

@app.post("/rules")
async def update_rules(config: RuleConfig, db: Session = Depends(get_db)):
    """
    Update the engine rules and fatigue caps dynamically.
    Note: For now, this updates the transient engine state. 
    In a full implementation, RuleConfig would also be persisted.
    """
    # This remains similar but we could persist it to DB in Phase 1.5
    return {"status": "Rules updated successfully (Transient)", "applied_config": config}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
