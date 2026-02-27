# Notification Prioritization Engine

A high-performance, explainable notification engine built with FastAPI. It classifies incoming events into **Now**, **Later**, or **Never** using a multi-stage decision pipeline.

## Core Architecture

```mermaid
graph TD
    A[Incoming Event] --> B[Deduplicator]
    B -- Duplicate --> C[Decision: NEVER]
    B -- New/Near-New --> D[Rules Engine]
    D --> E[AI Scoring Layer]
    E --> F[Fatigue Manager]
    F -- Fatigue + High Priority --> G[Decision: LATER]
    F -- Fatigue + Low Priority --> C
    F -- Clear --> H[Decision: NOW]
    
    G --> I[Deferred Queue]
    H --> J[Audit Trail]
    C --> J
    G --> J
```

## Advanced Features

- **✅ Near-Duplicate Detection**: Uses fuzzy string matching (Levenshtein distance) to catch slightly modified messages, not just exact hashes.
- **🧠 AI Scoring Layer**: A lightweight heuristic layer that assigns importance scores based on content and priority, used to influence "LATER" vs "NEVER" decisions.
- **⏳ Robust Fatigue Management**:
    - **Per-Channel Caps**: Limit push notifications without affecting critical emails.
    - **Daily & Hourly Caps**: Global limits to protect user experience.
    - **Cooldowns**: Enforces a minimum gap between notifications.
- **🔍 Explainable Audit logging**: Every decision includes a detailed breakdown: `priority`, `ai_score`, `rule_triggered`, and specific suppression reasons.
- **📥 Deferred Queue**: Notifications marked as `LATER` are stored in an in-memory queue, ready for scheduled delivery.

## Getting Started

### 1. Setup Environment
```bash
python -m venv venv
.\venv\Scripts\activate  # Windows
source venv/bin/activate # Linux/macOS
pip install -r requirements.txt
```

### 2. Run API & Tests
```bash
# Run Server
python -m uvicorn app.api.main:app --reload

# Run Tests
python -m pytest
```

## API Endpoints

- `POST /notify`: Process an event and get a detailed decision.
- `GET /audit/{user_id}`: View historical decisions for a user.
- `GET /deferred`: View notifications waiting in the "Later" queue.
- `POST /rules`: Update priority rules and fatigue caps dynamically.

## Example Request & Audit Trail

```bash
curl -X POST "http://127.0.0.1:8000/notify" \
     -H "Content-Type: application/json" \
     -d '{
           "user_id": "user123",
           "event_type": "alert",
           "title": "URGENT: Battery Low",
           "message": "Your battery is at 5%",
           "channel": "push",
           "priority_hint": 9
         }'
```

**Response (Audit Log included):**
```json
{
  "decision": "Now",
  "explanation": "Sent Now: Priority 9, AI Score 1.00. Passed checks.",
  "priority": 9,
  "ai_score": 1.0,
  "rule_triggered": "default",
  "fatigue_triggered": false,
  "duplicate_detected": false
}
```
