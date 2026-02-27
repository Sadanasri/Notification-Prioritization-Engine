from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from datetime import datetime
from enum import Enum

class Channel(str, Enum):
    PUSH = "push"
    EMAIL = "email"
    SMS = "sms"
    IN_APP = "in-app"

class Decision(str, Enum):
    NOW = "Now"
    LATER = "Later"
    NEVER = "Never"

class NotificationEvent(BaseModel):
    user_id: str
    event_type: str
    title: str
    message: str
    source: str
    priority_hint: Optional[int] = Field(None, ge=0, le=10)
    timestamp: Optional[datetime] = Field(default_factory=datetime.utcnow)
    channel: Channel
    metadata: Dict[str, Any] = Field(default_factory=dict)
    dedupe_key: Optional[str] = None
    expires_at: Optional[datetime] = None

class DecisionResult(BaseModel):
    decision: Decision
    explanation: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    event_id: Optional[str] = None
    
    # Audit trail / Explainability fields
    priority: Optional[int] = None
    ai_score: Optional[float] = None
    rule_triggered: Optional[str] = None
    fatigue_triggered: bool = False
    duplicate_detected: bool = False

class RuleConfig(BaseModel):
    priority_rules: Dict[str, int] = Field(default_factory=dict) # event_type -> priority
    # Global caps
    fatigue_caps: Dict[str, int] = Field(default_factory=lambda: {"hourly": 5, "daily": 20})
    # Per-channel caps (e.g., {"push": {"hourly": 3}, "sms": {"hourly": 1}})
    channel_caps: Dict[str, Dict[str, int]] = Field(default_factory=dict)
    cooldown_seconds: int = 60
