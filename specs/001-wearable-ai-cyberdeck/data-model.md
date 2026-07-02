# Data Model: Wearable AI Cyberdeck System

**Phase 1 output for**: [plan.md](plan.md)

## Entities

All entities are Python dataclasses in `src/models.py` with type hints on all fields.

### Detection

A single object detected by the vision pipeline.

| Field | Type | Description |
|-------|------|-------------|
| label | str | Object class name (e.g., "person", "chair", "car") |
| confidence | float | Detection confidence 0.0-1.0 (filtered at configurable threshold, default 0.50) |
| bbox | BoundingBox | Normalized bounding box coordinates |
| depth_mm | int \| None | Distance from camera in millimeters (None if stereo unavailable) |
| tracking_id | int \| None | Consistent ID across frames (None if tracker unavailable) |
| timestamp | float | Unix timestamp of the frame capture |

### BoundingBox

Normalized bounding box coordinates (0.0-1.0 relative to frame dimensions).

| Field | Type | Description |
|-------|------|-------------|
| x_min | float | Left edge (0.0-1.0) |
| y_min | float | Top edge (0.0-1.0) |
| x_max | float | Right edge (0.0-1.0) |
| y_max | float | Bottom edge (0.0-1.0) |

### VoiceCommand

A captured and transcribed user utterance.

| Field | Type | Description |
|-------|------|-------------|
| text | str | Transcribed text from faster-whisper |
| audio_path | str \| None | Path to saved WAV file (None if audio saving disabled) |
| confidence | float | Transcription confidence 0.0-1.0 |
| wake_word_triggered | bool | True if this command was preceded by wake-word detection |
| timestamp | float | Unix timestamp of utterance start |
| duration_s | float | Duration of the audio capture in seconds |

### BiometricReading

A single heart rate and RR-interval sample from the Polar H10.

| Field | Type | Description |
|-------|------|-------------|
| heart_rate_bpm | int | Instantaneous heart rate in beats per minute |
| rr_intervals_ms | list[int] | RR-intervals in milliseconds (may contain 0-3 values per notification) |
| anomaly | AnomalyType | Enum: NORMAL, SPIKE, DROP |
| timestamp | float | Unix timestamp of the BLE notification |

### AnomalyType

Enum for biometric anomaly classification.

| Value | Meaning |
|-------|---------|
| NORMAL | Heart rate within expected range |
| SPIKE | HR increased by more than threshold (default 20 BPM) within window (default 60s) |
| DROP | HR decreased by more than threshold within window |

### ContextSnapshot

The unified state of the world maintained by the orchestrator.

| Field | Type | Description |
|-------|------|-------------|
| detections | list[Detection] | Current frame's detections (most recent only) |
| last_command | VoiceCommand \| None | Most recent voice command (None if no command yet) |
| biometrics | BiometricReading \| None | Most recent HR reading (None if strap not connected) |
| active_modules | dict[str, ModuleStatus] | Module name → status mapping |
| timestamp | float | Unix timestamp of last context update |

### ModuleStatus

Health state of a registered module.

| Field | Type | Description |
|-------|------|-------------|
| name | str | Module identifier (e.g., "vision", "voice", "biometrics") |
| state | ModuleState | Enum: INITIALIZING, ACTIVE, FAILED, STOPPED |
| last_heartbeat | float | Unix timestamp of last successful data from this module |
| error | str \| None | Error message if state is FAILED |

### ModuleState

Enum for module lifecycle states.

| Value | Meaning |
|-------|---------|
| INITIALIZING | Module is starting up (init() called, not yet producing data) |
| ACTIVE | Module is running and producing data |
| FAILED | Module crashed or peripheral disconnected |
| STOPPED | Module was intentionally shut down |

### Rule

A configurable trigger-action pair evaluated by the rules engine.

| Field | Type | Description |
|-------|------|-------------|
| name | str | Human-readable rule name |
| priority | int | Lower number = higher priority. Used for conflict resolution. |
| conditions | list[Condition] | List of conditions joined by AND logic |
| action_type | str | Registered action handler name (e.g., "voice", "log") |
| action_payload | dict | Arguments passed to the action handler |
| enabled | bool | Whether the rule is active |

### Condition

A single boolean condition evaluated against the context snapshot.

| Field | Type | Description |
|-------|------|-------------|
| field | str | Dot-notation path into ContextSnapshot (e.g., "biometrics.anomaly") |
| operator | str | Comparison: "eq", "neq", "gt", "lt", "gte", "lte", "contains" |
| value | Any | Expected value to compare against |

### BusMessage

A typed message on the internal message bus.

| Field | Type | Description |
|-------|------|-------------|
| topic | str | Message topic (e.g., "vision.detections", "biometrics.reading") |
| payload | Any | The data — one of the entities above |
| timestamp | float | Unix timestamp of publish |
| source | str | Module name that published this message |

## Message Bus Topics

| Topic | Payload Type | Publisher | Subscribers |
|-------|-------------|-----------|-------------|
| vision.detections | list[Detection] | vision.py | orchestrator |
| voice.wake | None | wakeword.py | stt.py (triggers recording) |
| voice.command | VoiceCommand | stt.py | orchestrator |
| voice.speak | str | actions.py, llm.py | tts.py |
| biometrics.reading | BiometricReading | biometrics.py | orchestrator |
| biometrics.alert | BiometricReading | biometrics.py | orchestrator, rules |
| module.status | ModuleStatus | all modules | orchestrator |
| rules.action | Rule | rules.py | actions.py |

## State Transitions

### ModuleState Lifecycle

```text
INITIALIZING ──→ ACTIVE ──→ FAILED ──→ INITIALIZING (reconnect)
     │                         │
     └──→ FAILED               └──→ STOPPED (shutdown)
              │
              └──→ INITIALIZING (retry)
```

### Voice Pipeline State

```text
LISTENING (wake word) ──→ RECORDING (command) ──→ TRANSCRIBING ──→ PROCESSING ──→ SPEAKING
     ↑                        │                                         │            │
     │                        └──→ TIMEOUT (5s silence)                 │            │
     │                                    │                             │            │
     └────────────────────────────────────┴─────────────────────────────┴────────────┘
                                    (return to LISTENING)

INTERRUPT: rules.action with voice type → cancel current state → SPEAKING → LISTENING
```

## Relationships

- ContextSnapshot aggregates latest Detection[], VoiceCommand, BiometricReading, and ModuleStatus[]
- Rule references ContextSnapshot fields via Condition.field dot-notation
- Rule triggers Action execution via action_type + action_payload
- BusMessage wraps any entity for inter-module transport
- ModuleStatus is published by each module and collected by the orchestrator
