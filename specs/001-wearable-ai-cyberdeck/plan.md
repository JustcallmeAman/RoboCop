# Implementation Plan: Wearable AI Cyberdeck System

**Branch**: `001-wearable-ai-cyberdeck` | **Date**: 2026-05-16 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-wearable-ai-cyberdeck/spec.md`

## Summary

Build a wearable AI assistant running on a Jetson Orin Nano Super with four async modules — vision (OAK-D Lite via DepthAI), voice (OpenWakeWord + faster-whisper + Piper TTS), biometrics (Polar H10 via Bleak BLE), and a central orchestrator with a rule engine and FastAPI inspection endpoint. All modules run as asyncio coroutines communicating over an internal message bus. Configuration via a single YAML file. Fully offline, no Docker, managed with uv.

## Technical Context

**Language/Version**: Python 3.11 (see Complexity Tracking for constitution deviation from 3.10)

**Primary Dependencies**:
- DepthAI SDK (v3 API) — OAK-D Lite vision pipeline
- OpenWakeWord — on-device wake-word detection
- faster-whisper (CTranslate2) — on-device speech-to-text
- Piper TTS — on-device text-to-speech
- Bleak — async BLE communication with Polar H10
- FastAPI + uvicorn — orchestrator local API
- PyYAML — configuration loading
- Ollama (qwen2.5:3b) — LLM reasoning for voice commands

**Concurrency**: asyncio event loop. Modules run as async coroutines. Inter-module communication via asyncio.Queue message bus.

**Storage**: Local flat files (JSONL) for sensor data logging. YAML for configuration.

**Testing**: pytest + pytest-asyncio. Mock sensor inputs for isolated module testing.

**Target Platform**: Ubuntu 22.04 (JetPack 6.x), NVIDIA Jetson Orin Nano Super (ARM64)

**Project Type**: Embedded wearable system / always-on daemon

**Performance Goals**: 5s e2e voice loop, 15 FPS vision, 500ms wake-word latency, 200ms rule evaluation, 90s cold boot

**Constraints**: 7GB memory ceiling, fully offline, on-camera vision inference (MyriadX), single YAML config

**Scale/Scope**: Single user, single device, 4 sensor modules + orchestrator

**Package Management**: uv (see Complexity Tracking for constitution deviation from requirements.txt)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Status | Evidence |
|-----------|--------|----------|
| I. Real-Time Performance | ✅ Pass | SC-001 through SC-004 define concrete targets matching constitution: 5s e2e, 1.5s STT, 15 FPS vision, 500ms wake word. PERF_DEGRADED logging planned. |
| II. Hardware Constraint Awareness | ✅ Pass | Memory budget: LLM ~1.9GB + Whisper ~0.8GB + OpenWakeWord ~0.1GB + FastAPI ~0.1GB + Python overhead ~0.5GB = ~3.4GB + OS ~0.8GB = ~4.2GB (under 7GB). Vision on MyriadX (0GB Jetson GPU). Fully offline. |
| III. Modular Software Architecture | ✅ Pass | 4 sensor modules + orchestrator, each with init/shutdown, async interfaces, testable in isolation with mocks. agent_loop (orchestrator) is sole coordinator. |
| IV. Safety & Graceful Degradation | ✅ Pass | FR-019/FR-020 require fault isolation. Orchestrator tracks active modules. Rules engine for life-safety with deterministic logic. |
| V. Code Quality Standards | ⚠️ Deviation | Python 3.11 instead of constitution's 3.10; uv instead of requirements.txt. Both justified in Complexity Tracking below. Type hints required on all public APIs. Sensor abstractions enforced. |
| VI. Documentation Standards | ✅ Pass | Each module will reference hardware setup scripts. Calibration procedures documented per sensor. |

## Project Structure

### Documentation (this feature)

```text
specs/001-wearable-ai-cyberdeck/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output
│   └── orchestrator-api.md
└── tasks.md             # Phase 2 output (/speckit-tasks)
```

### Source Code (repository root)

```text
src/
├── config.py            # YAML config loader, shared constants
├── models.py            # Dataclasses: Detection, VoiceCommand, BiometricReading, etc.
├── bus.py               # Message bus (asyncio.Queue-based pub/sub)
├── vision.py            # OAK-D Lite pipeline via DepthAI SDK
├── wakeword.py          # OpenWakeWord listener
├── stt.py               # faster-whisper transcription
├── tts.py               # Piper TTS + Bluetooth audio output
├── llm.py               # Ollama client for command processing
├── biometrics.py        # Polar H10 BLE via Bleak
├── rules.py             # Rule engine — evaluates context, fires actions
├── actions.py           # Pluggable action handlers (voice, log, etc.)
├── orchestrator.py      # Context manager + FastAPI server
└── agent_loop.py        # Main entry: boots modules, runs event loop

tests/
├── test_vision.py
├── test_voice.py
├── test_biometrics.py
├── test_orchestrator.py
├── test_rules.py
├── test_bus.py
└── conftest.py          # Shared fixtures, mock sensor factories

config.yml               # Single YAML configuration file
pyproject.toml           # uv project definition
```

**Structure Decision**: Single project layout. All modules are `.py` files in `src/`. Tests mirror module names in `tests/`. No package directories until a module exceeds ~300 lines. This matches the existing repo structure and constitution Principle III.

## Complexity Tracking

> **Justified deviations from Constitution Check**

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Python 3.11 instead of 3.10 | OpenWakeWord and Bleak require Python 3.11+ features (ExceptionGroup, TaskGroup). JetPack 6.x ships 3.10 but 3.11 is installable via deadsnakes PPA or uv python install. | Staying on 3.10 would require forking or patching two core dependencies. |
| uv instead of requirements.txt | uv provides lockfile reproducibility, faster installs, and built-in Python version management — critical for ARM64 where pip resolution is slow and fragile. | requirements.txt lacks lockfiles and cross-platform resolution. uv generates requirements.txt as an export if needed. |
