from typing import Dict, Optional
from ..models.schemas import NotificationEvent, Decision, DecisionResult, RuleConfig
from .deduplicator import Deduplicator
from .fatigue_manager import FatigueManager
from sqlalchemy.orm import Session
from ..models.orm import AuditLogEntry, DeferredNotification
import json

import asyncio
import random

class ScoringLayer:
    """A sophisticated scoring layer with time-sensitivity and sentiment mocks."""
    
    async def get_score_async(self, event: NotificationEvent) -> float:
        """
        Simulates an asynchronous AI scoring call with potential delay.
        Includes a fail-safe timeout.
        """
        try:
            # Simulate network latency or AI processing
            # Occasionally slow down to test fail-safe
            delay = 2.0 if random.random() < 0.1 else 0.1
            await asyncio.sleep(delay)
            
            base_score = (event.priority_hint or 5) / 10.0
            
            # 1. Sentiment/Content Boost
            content = (event.title + " " + event.message).lower()
            urgent_keywords = ["urgent", "important", "alert", "critical", "broken"]
            if any(word in content for word in urgent_keywords):
                base_score = min(1.0, base_score + 0.3)
                
            # 2. Time Sensitivity (Mock)
            # If "nighttime" (e.g. 11pm - 7am UTC), deprioritize non-urgent
            current_hour = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).hour
            is_quiet_hours = current_hour < 7 or current_hour >= 23
            if is_quiet_hours and base_score < 0.8:
                base_score *= 0.5 # Significant drop during quiet hours
                
            return float(base_score)
        except Exception:
            return (event.priority_hint or 5) / 10.0 # Fallback score

class DeferredQueue:
    """Persistent queue for LATER notifications using SQLite."""
    def __init__(self, db: Session):
        self.db = db

    def push(self, event: NotificationEvent):
        deferred = DeferredNotification(
            user_id=event.user_id,
            event_type=event.event_type,
            title=event.title,
            message=event.message,
            channel=event.channel.value,
            priority_hint=event.priority_hint,
            metadata_json=event.metadata,
            expires_at=event.expires_at
        )
        self.db.add(deferred)
        self.db.commit()
        print(f"Queue: Deferred event {event.event_type} for user {event.user_id} persisted in DB.")

    def get_all(self) -> list[DeferredNotification]:
        return self.db.query(DeferredNotification).filter(DeferredNotification.is_processed == False).all()

class RulesEngine:
    def __init__(self, config: Optional[RuleConfig] = None):
        self.config = config or RuleConfig()

    def get_priority(self, event: NotificationEvent) -> int:
        priority = self.config.priority_rules.get(event.event_type)
        if priority is not None:
            return priority
        return event.priority_hint if event.priority_hint is not None else 5

class PrioritizationEngine:
    def __init__(self, db: Session):
        self.db = db
        self.deduplicator = Deduplicator()
        self.fatigue_manager = FatigueManager(db=db)
        self.rules_engine = RulesEngine()
        self.scoring_layer = ScoringLayer()
        self.deferred_queue = DeferredQueue(db=db)

    async def process_event(self, event: NotificationEvent) -> DecisionResult:
        result = DecisionResult(
            decision=Decision.NOW,
            explanation="",
            event_id=event.dedupe_key
        )
        
        try:
            print(f"Engine: Processing event {event.event_type} for {event.user_id}")
            
            # 1. Deduplication (Skip if it's a worker retry)
            if event.source == "worker_retry":
                is_dup, dup_reason = False, "Worker retry: skipping duplication check"
            else:
                is_dup, dup_reason = self.deduplicator.is_duplicate(event)
            
            result.duplicate_detected = is_dup
            if is_dup:
                result.decision = Decision.NEVER
                result.explanation = f"Suppressed: {dup_reason}"
                self._persist_audit(event, result)
                return result

            # 2. Priority Check
            priority = self.rules_engine.get_priority(event)
            result.priority = priority
            result.rule_triggered = f"rule:{event.event_type}" if event.event_type in self.rules_engine.config.priority_rules else "default"
            
            # 3. AI Scoring with Fail-safe Timeout
            try:
                ai_score = await asyncio.wait_for(self.scoring_layer.get_score_async(event), timeout=0.5)
            except asyncio.TimeoutError:
                print("Engine: AI Scoring timed out! Using fallback logic.")
                ai_score = (priority) / 10.0
                result.explanation += "(AI Scoring Timeout - Falback applied) "
            
            result.ai_score = ai_score

            # 4. Fatigue Check
            is_fatigued, fatigue_reason = self.fatigue_manager.is_fatigued(event, self.rules_engine.config)
            result.fatigue_triggered = is_fatigued
            
            # 5. Final Decision Logic
            is_urgent = priority >= 8 or ai_score >= 0.8

            if is_fatigued:
                if is_urgent:
                    result.decision = Decision.LATER
                    result.explanation += f"Deferred: High priority ({priority}) or score ({ai_score:.2f}) but {fatigue_reason}."
                    self.deferred_queue.push(event)
                else:
                    result.decision = Decision.NEVER
                    result.explanation += f"Suppressed: {fatigue_reason}"
            else:
                result.decision = Decision.NOW
                prefix = f"({dup_reason}) " if event.source == "worker_retry" else ""
                result.explanation += f"{prefix}Sent Now: Priority {priority}, AI Score {ai_score:.2f}. Passed checks."
                self.fatigue_manager.record_sent(event.user_id, event.channel.value)

            self._persist_audit(event, result)
            return result

        except Exception as e:
            import traceback
            traceback.print_exc()
            result.decision = Decision.NOW
            result.explanation = f"Sent Now (Fail-safe): An internal error occurred ({str(e)})."
            return result

    def _persist_audit(self, event: NotificationEvent, result: DecisionResult):
        audit = AuditLogEntry(
            user_id=event.user_id,
            event_type=event.event_type,
            channel=event.channel.value,
            decision=result.decision.value,
            explanation=result.explanation,
            priority=result.priority,
            ai_score=result.ai_score,
            rule_triggered=result.rule_triggered,
            fatigue_triggered=result.fatigue_triggered,
            duplicate_detected=result.duplicate_detected,
            payload=event.model_dump(mode='json')
        )
        self.db.add(audit)
        self.db.commit()
