import datetime
from sqlalchemy.orm import Session
from sqlalchemy import desc
from ..models.schemas import NotificationEvent, RuleConfig
from ..models.orm import NotificationHistory

class FatigueManager:
    def __init__(self, db: Session, hourly_cap: int = 5, daily_cap: int = 20, cooldown_seconds: int = 60):
        self.db = db
        self.hourly_cap = hourly_cap
        self.daily_cap = daily_cap
        self.cooldown_seconds = cooldown_seconds

    def is_fatigued(self, event: NotificationEvent, config: RuleConfig) -> tuple[bool, str]:
        user_id = event.user_id
        channel = event.channel.value
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

        # 1. Cooldown Check (Global per user)
        last_sent = self.db.query(NotificationHistory)\
            .filter(NotificationHistory.user_id == user_id)\
            .order_by(desc(NotificationHistory.timestamp))\
            .first()
        
        if last_sent:
            time_since_last = (now - last_sent.timestamp).total_seconds()
            cooldown = config.cooldown_seconds if hasattr(config, "cooldown_seconds") else self.cooldown_seconds
            if time_since_last < cooldown:
                return True, f"User in cooldown ({int(cooldown - time_since_last)}s remaining)"

        # 2. Daily Cap (Global)
        day_ago = now - datetime.timedelta(days=1)
        daily_count = self.db.query(NotificationHistory)\
            .filter(NotificationHistory.user_id == user_id)\
            .filter(NotificationHistory.timestamp >= day_ago)\
            .count()
        
        daily_cap = config.fatigue_caps.get("daily", self.daily_cap)
        if daily_count >= daily_cap:
            return True, f"Global daily cap reached ({daily_count}/{daily_cap} notifications)"

        # 3. Hourly Cap (Global)
        hour_ago = now - datetime.timedelta(hours=1)
        hourly_count = self.db.query(NotificationHistory)\
            .filter(NotificationHistory.user_id == user_id)\
            .filter(NotificationHistory.timestamp >= hour_ago)\
            .count()
        
        hourly_cap = config.fatigue_caps.get("hourly", self.hourly_cap)
        if hourly_count >= hourly_cap:
            return True, f"Global hourly cap reached ({hourly_count}/{hourly_cap} notifications)"

        # 4. Per-Channel Caps
        channel_config = config.channel_caps.get(channel, {})
        if channel_config:
            ch_hourly_count = self.db.query(NotificationHistory)\
                .filter(NotificationHistory.user_id == user_id)\
                .filter(NotificationHistory.channel == channel)\
                .filter(NotificationHistory.timestamp >= hour_ago)\
                .count()
            
            if "hourly" in channel_config and ch_hourly_count >= channel_config["hourly"]:
                return True, f"Channel ({channel}) hourly cap reached ({ch_hourly_count} notifications)"

        return False, "User not fatigued"

    def record_sent(self, user_id: str, channel: str):
        history = NotificationHistory(
            user_id=user_id,
            channel=channel,
            timestamp=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        )
        self.db.add(history)
        self.db.commit()
