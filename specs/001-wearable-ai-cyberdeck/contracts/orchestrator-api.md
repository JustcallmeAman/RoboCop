# Orchestrator API Contract

**Server**: FastAPI on uvicorn, bound to `127.0.0.1:8000`
**Auth**: None (localhost only, single-user device)
**Format**: JSON request/response

## Endpoints

### GET /context

Returns the current ContextSnapshot — the unified world state.

**Response 200**:
```json
{
  "detections": [
    {
      "label": "person",
      "confidence": 0.87,
      "bbox": {"x_min": 0.1, "y_min": 0.2, "x_max": 0.5, "y_max": 0.9},
      "depth_mm": 2400,
      "tracking_id": 3,
      "timestamp": 1747392000.123
    }
  ],
  "last_command": {
    "text": "what do you see",
    "confidence": 0.92,
    "wake_word_triggered": true,
    "timestamp": 1747391995.456,
    "duration_s": 1.8
  },
  "biometrics": {
    "heart_rate_bpm": 72,
    "rr_intervals_ms": [833, 830],
    "anomaly": "NORMAL",
    "timestamp": 1747392000.001
  },
  "active_modules": {
    "vision": {"name": "vision", "state": "ACTIVE", "last_heartbeat": 1747392000.123, "error": null},
    "voice": {"name": "voice", "state": "ACTIVE", "last_heartbeat": 1747391995.456, "error": null},
    "biometrics": {"name": "biometrics", "state": "ACTIVE", "last_heartbeat": 1747392000.001, "error": null}
  },
  "timestamp": 1747392000.123
}
```

### GET /modules

Returns the status of all registered modules.

**Response 200**:
```json
{
  "modules": {
    "vision": {"name": "vision", "state": "ACTIVE", "last_heartbeat": 1747392000.123, "error": null},
    "voice": {"name": "voice", "state": "ACTIVE", "last_heartbeat": 1747391995.456, "error": null},
    "biometrics": {"name": "biometrics", "state": "FAILED", "last_heartbeat": 1747391800.000, "error": "BLE disconnected"}
  }
}
```

### GET /rules

Returns all configured rules and their current state.

**Response 200**:
```json
{
  "rules": [
    {
      "name": "stress_in_crowd",
      "priority": 1,
      "conditions": [
        {"field": "biometrics.anomaly", "operator": "eq", "value": "SPIKE"},
        {"field": "detections", "operator": "contains", "value": "person"}
      ],
      "action_type": "voice",
      "action_payload": {"text": "I notice your heart rate is elevated. Try a deep breath."},
      "enabled": true
    }
  ]
}
```

### GET /health

Returns system health summary.

**Response 200**:
```json
{
  "status": "operational",
  "uptime_s": 3600.5,
  "active_modules": 3,
  "failed_modules": 0,
  "rules_loaded": 5
}
```

**Response 503** (degraded — one or more modules failed):
```json
{
  "status": "degraded",
  "uptime_s": 3600.5,
  "active_modules": 2,
  "failed_modules": 1,
  "rules_loaded": 5
}
```

### POST /modules/{name}/restart

Request a module restart (re-runs init for that module).

**Response 200**:
```json
{"message": "Module 'biometrics' restart initiated", "state": "INITIALIZING"}
```

**Response 404**:
```json
{"error": "Module 'unknown' not registered"}
```

## Error Format

All error responses follow:
```json
{
  "error": "Human-readable error message"
}
```

## Notes

- All endpoints are read-only except `/modules/{name}/restart`
- No authentication — server binds to 127.0.0.1 only
- Context is served from in-memory state, not persisted storage
- OpenAPI docs available at `http://127.0.0.1:8000/docs`
