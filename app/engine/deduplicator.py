import hashlib
import time
from typing import Dict, Optional, Tuple
from fuzzywuzzy import fuzz
from ..models.schemas import NotificationEvent

class Deduplicator:
    def __init__(self, ttl_seconds: int = 3600, fuzzy_threshold: int = 85):
        self.ttl = ttl_seconds
        self.fuzzy_threshold = fuzzy_threshold
        # Stores hash -> timestamp
        self.exact_seen: Dict[str, float] = {}
        # Stores user_id -> [(content, timestamp)]
        self.content_history: Dict[str, list] = {}

    def _generate_exact_hash(self, event: NotificationEvent) -> str:
        if event.dedupe_key:
            return event.dedupe_key
        
        # Fallback: Hash of critical fields
        payload = f"{event.user_id}:{event.event_type}:{event.title}:{event.message}"
        return hashlib.md5(payload.encode()).hexdigest()

    def is_duplicate(self, event: NotificationEvent) -> Tuple[bool, str]:
        current_time = time.time()
        
        # 1. Exact Duplicate Check
        exact_hash = self._generate_exact_hash(event)
        if exact_hash in self.exact_seen:
            last_seen = self.exact_seen[exact_hash]
            if current_time - last_seen < self.ttl:
                return True, f"Exact duplicate detected (hash: {exact_hash})"
        
        # 2. Near-Duplicate Check (Fuzzy Content Matching)
        user_history = self.content_history.get(event.user_id, [])
        # Cleanup old history
        user_history = [(c, t) for c, t in user_history if current_time - t < self.ttl]
        self.content_history[event.user_id] = user_history

        current_content = f"{event.title} {event.message}"
        for past_content, past_time in user_history:
            ratio = fuzz.ratio(current_content, past_content)
            if ratio >= self.fuzzy_threshold:
                return True, f"Near-duplicate detected ({ratio}% similarity with recent notification)"

        # Not a duplicate, update history
        self.exact_seen[exact_hash] = current_time
        if event.user_id not in self.content_history:
            self.content_history[event.user_id] = []
        self.content_history[event.user_id].append((current_content, current_time))
        
        return False, "New event"

    def clear_expired(self):
        current_time = time.time()
        self.exact_seen = {h: t for h, t in self.exact_seen.items() if current_time - t < self.ttl}
