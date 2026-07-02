# Research: Wearable AI Cyberdeck System

**Phase 0 output for**: [plan.md](plan.md)

## 1. DepthAI v3 API — OAK-D Lite Vision Pipeline

**Decision**: Use DepthAI SDK v3 API with `dai.node.Camera`, `dai.node.NeuralNetwork`, and `dai.node.StereoDepth` nodes. Run MobileNet SSD on the MyriadX VPU. Use the built-in object tracker node for cross-frame tracking.

**Rationale**: DepthAI v3 is already installed on the Jetson (v3.6.1). The v3 API is significantly different from v2 — it uses `pipeline.start()`/`pipeline.stop()` instead of `dai.Device(pipeline)`, and `cam.build()` must be called before `requestOutput()`. No XLinkOut nodes needed. The MyriadX runs inference at zero Jetson GPU cost, which is critical for the 7GB memory budget.

**Alternatives considered**:
- DepthAI v2 API: deprecated, would require downgrade, different node naming
- Running YOLO on Jetson GPU: would consume ~0.5-1GB GPU memory needed for LLM headroom
- OpenCV DNN module: no on-camera inference, slower than MyriadX pipeline

**Key findings**:
- MobileNet SSD on MyriadX sustains 25-30 FPS (well above 15 FPS floor)
- Stereo depth requires both CAM_B and CAM_C (stereo pair) configured alongside CAM_A (RGB)
- Object tracker node (`dai.node.ObjectTracker`) provides `tracklets` with unique IDs across frames
- Confidence threshold is configurable at the detection network node level
- Detection output includes: label, confidence, xmin/ymin/xmax/ymax (normalized), depth (mm from stereo)

## 2. OpenWakeWord — Wake-Word Detection

**Decision**: Use OpenWakeWord with a pre-trained model (e.g., "hey jarvis" or custom-trained). Run inference on CPU in a dedicated async coroutine that continuously reads from the microphone.

**Rationale**: OpenWakeWord is lightweight (~50MB RAM), runs on CPU, supports custom wake words via fine-tuning, and has Python async compatibility. It processes 80ms audio chunks with ~100ms inference latency, well within the 500ms target.

**Alternatives considered**:
- Porcupine (Picovoice): proprietary, requires license key, not fully offline-free
- Snowboy: deprecated, no longer maintained
- Vosk wake-word: heavier, designed for continuous recognition not just wake words
- Custom keyword spotting: would require training infrastructure, overkill for v1

**Key findings**:
- OpenWakeWord uses ONNX Runtime for inference — works on ARM64 CPU
- Pre-trained models available: "hey mycroft", "alexa", "hey jarvis"
- Custom wake word training requires ~50 positive examples and ~500 negative examples
- Audio format: 16kHz mono PCM (matches ReSpeaker output)
- Integration pattern: continuous audio stream → chunk into 80ms frames → feed to model → threshold check
- False positive rate tunable via confidence threshold (default 0.5)

## 3. faster-whisper — On-Device STT

**Decision**: Use faster-whisper with the `small` model in int8 quantization on CPU. Already installed and tested on the Jetson.

**Rationale**: faster-whisper is 4-6x faster than original Whisper, uses CTranslate2 backend, and the `small` model (244MB) balances accuracy and performance. Int8 quantization on the 6-core ARM CPU provides sub-1.5s transcription for typical utterances (5-15 seconds of speech).

**Alternatives considered**:
- Whisper.cpp: C++ implementation, slightly faster but harder to integrate with Python async
- Vosk: lower accuracy for conversational speech, especially with accents
- Whisper (original): 4-6x slower, too much memory

**Key findings**:
- Transcription of a 5-second utterance: ~0.8-1.2s on Jetson CPU
- Model loaded once at init, ~800MB RAM
- Async integration: run transcription in `asyncio.to_thread()` to avoid blocking the event loop
- VAD (Voice Activity Detection) built-in — can detect speech end automatically
- Language parameter: set to "en" to avoid language detection overhead

## 4. Bleak — Async BLE for Polar H10

**Decision**: Use Bleak for BLE communication. Connect to Polar H10 using the Heart Rate Service (UUID 0x180D) and Heart Rate Measurement characteristic (UUID 0x2A37).

**Rationale**: Bleak is the standard async BLE library for Python, works on Linux (BlueZ backend), and has native asyncio support. The Polar H10 exposes standard BLE GATT profiles — no proprietary protocol needed.

**Alternatives considered**:
- pygatt: synchronous, requires wrapping for async
- bluepy: Linux-only but not async-native, no longer actively maintained
- pybluez: classic Bluetooth only, doesn't support BLE

**Key findings**:
- Polar H10 MAC address: known at config time, no scanning needed
- Heart Rate Measurement characteristic (0x2A37) format:
  - Byte 0: flags (bit 0 = HR format, bit 4 = RR-interval present)
  - Bytes 1-2: heart rate (uint8 or uint16 depending on flags)
  - Remaining bytes: RR-intervals in 1/1024 second units
- Notification-based: subscribe to characteristic, receive callbacks on each beat
- Reconnection: Bleak's `BleakClient` supports disconnect callbacks. Reconnect loop with configurable retry interval (default 30s).
- BLE and classic Bluetooth (Shokz audio) can coexist — they use different radio channels

## 5. asyncio Message Bus Architecture

**Decision**: Use a custom lightweight message bus built on `asyncio.Queue`. Each module publishes typed messages to named topics. The orchestrator subscribes to all topics to build the context snapshot. Other modules can subscribe to specific topics as needed.

**Rationale**: `asyncio.Queue` is stdlib, zero dependencies, and sufficient for single-process pub/sub. pypubsub is synchronous and would require wrapping. A custom bus keeps the architecture simple while supporting the pluggable module pattern from the spec.

**Alternatives considered**:
- pypubsub: synchronous dispatch, would need asyncio bridge
- aiopubsub: unmaintained, last release 2019
- Redis pub/sub: overkill for single-process, adds external dependency
- Direct function calls between modules: violates module isolation (constitution Principle III)

**Key findings**:
- Topics: `vision.detections`, `voice.command`, `voice.transcript`, `biometrics.reading`, `biometrics.alert`, `rules.action`, `module.status`
- Message format: typed dataclass with `topic: str`, `timestamp: float`, `payload: Any`
- Bus implementation: dict of topic → list of `asyncio.Queue` (one per subscriber)
- `publish(topic, payload)` puts to all subscriber queues for that topic
- `subscribe(topic) -> asyncio.Queue` returns a queue the subscriber reads from
- Backpressure: queues have maxsize (default 100). If full, oldest message is dropped (matches spec edge case for vision frame dropping)

## 6. FastAPI Orchestrator API

**Decision**: Run FastAPI on uvicorn bound to `127.0.0.1:8000` as an async task within the main event loop. Expose read-only endpoints for context inspection and a module registration endpoint for extensibility.

**Rationale**: FastAPI is async-native, integrates naturally with the asyncio event loop, and provides automatic OpenAPI docs. Running on localhost only — no external access, no auth needed (constitution: no network exposure for co-located modules).

**Alternatives considered**:
- Flask: synchronous, would need separate thread
- Raw HTTP server (aiohttp): works but no auto-docs, more boilerplate
- Unix socket: harder to inspect from a browser, no OpenAPI
- gRPC: overkill for local inspection, adds protobuf dependency

**Key findings**:
- Endpoints defined in contracts/orchestrator-api.md
- uvicorn runs as `asyncio.create_task()` within the main event loop — no separate process
- Context snapshot is served from the orchestrator's in-memory state (no DB)
- Rule configuration endpoint accepts YAML rule definitions

## 7. Configuration — Single YAML File

**Decision**: Single `config.yml` at repo root. Loaded once at startup by `config.py`. Sections map to modules. Environment variable overrides supported via `${VAR}` syntax for secrets.

**Rationale**: YAML is human-readable, supports comments (unlike JSON), and PyYAML is already a common dependency. One file keeps configuration discoverable. Environment variable expansion handles secrets without putting them in the file.

**Alternatives considered**:
- TOML: Python 3.11 has built-in `tomllib` but YAML is more natural for nested config
- .env + Python constants: no nested structure, harder to configure rules
- Multiple config files per module: harder to discover, more files to manage

**Key findings**:
- Config sections: `vision`, `voice`, `biometrics`, `orchestrator`, `rules`, `logging`
- Each section maps to keyword arguments for that module's `init()` function
- Rules defined inline in the config under `rules:` as a list of condition/action pairs
- Logging section configures: log directory, rotation threshold, JSONL format
- Example structure documented in quickstart.md
