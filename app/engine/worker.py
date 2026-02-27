from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.orm import Session
from app.database.db import SessionLocal
from app.engine.classifier import PrioritizationEngine
from app.models.orm import DeferredNotification
from app.models.schemas import NotificationEvent, Channel
import datetime
import asyncio

scheduler = AsyncIOScheduler()

async def process_deferred_jobs():
    """
    Periodically called to re-process deferred notifications.
    """
    db: Session = SessionLocal()
    try:
        # Get pending notifications that haven't expired
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        pending = db.query(DeferredNotification).filter(
            DeferredNotification.is_processed == False,
            (DeferredNotification.expires_at == None) | (DeferredNotification.expires_at > now)
        ).all()

        if not pending:
            return

        print(f"Worker: Found {len(pending)} pending notifications to re-process.")
        engine = PrioritizationEngine(db=db)

        for item in pending:
            # Re-construct event
            event = NotificationEvent(
                user_id=item.user_id,
                event_type=item.event_type,
                title=item.title,
                message=item.message,
                source="worker_retry",
                channel=Channel(item.channel),
                priority_hint=item.priority_hint,
                metadata=item.metadata_json or {},
                expires_at=item.expires_at
            )

            # Re-process
            decision = await engine.process_event(event)
            
            if decision.decision.value == "Now":
                item.is_processed = True
                print(f"Worker: Successfully sent deferred notification for {item.user_id}")
            elif decision.decision.value == "Never":
                item.is_processed = True
                print(f"Worker: Suppressed deferred notification for {item.user_id} during retry")
            
            db.commit()

    except Exception as e:
        print(f"Worker Error: {str(e)}")
    finally:
        db.close()

def start_worker():
    if not scheduler.running:
        scheduler.add_job(process_deferred_jobs, 'interval', seconds=30)
        scheduler.start()
        print("Worker: Background scheduler started.")

def stop_worker():
    if scheduler.running:
        scheduler.shutdown()
        print("Worker: Background scheduler stopped.")
