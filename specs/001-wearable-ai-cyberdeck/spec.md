# Feature Specification: Wearable AI Cyberdeck System

**Feature Branch**: `001-wearable-ai-cyberdeck`

**Created**: 2026-05-16

**Status**: Draft

**Input**: User description: "Build a wearable AI assistant system running on a NVIDIA Jetson Orin Nano Super developer kit. The system is designed to be worn as a cyberdeck — a portable, body-worn computer that augments the user's perception and interaction with the environment."

## Clarifications

### Session 2026-05-16

- Q: What types of actions can rules trigger? → A: Actions are pluggable — voice, log, or future outputs (haptic, display) via an action interface. Each rule specifies which action type to execute.
- Q: What happens when a rule fires during an active voice interaction? → A: Rules interrupt — the rule response plays immediately, preempting the current voice interaction. The interrupted interaction is not resumed.
- Q: What minimum confidence score should detections meet to enter the context? → A: 50% minimum confidence, configurable per deployment.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Voice-Activated Assistant (Priority: P1)

The user is wearing the cyberdeck and wants to interact with the AI assistant using voice commands. They say the wake word, the system activates, they speak a command or question, and the system responds through the bone conduction headphones as a private whisper in their ear. The entire interaction happens without the user touching any device or looking at any screen.

**Why this priority**: Voice is the primary interaction method for a wearable system. Without a working voice loop, none of the other modules can deliver value to the user. This is the MVP — everything else builds on top of it.

**Independent Test**: Can be fully tested by speaking the wake word, issuing a voice command, and verifying the system responds audibly through the headphones. Delivers value as a standalone voice assistant even without vision or biometrics.

**Acceptance Scenarios**:

1. **Given** the system is running and the microphone is active, **When** the user says the wake word, **Then** the system begins listening for a command within 500ms.
2. **Given** the system is listening after wake-word detection, **When** the user speaks a command, **Then** the system transcribes the speech, processes it, and delivers an audio response through the headphones.
3. **Given** the system is in wake-word listening mode, **When** ambient noise occurs without the wake word, **Then** the system does not activate or respond.
4. **Given** the system is listening for a command, **When** the user stops speaking and 3 seconds of silence pass, **Then** the system treats the captured audio as the complete command and begins processing.

---

### User Story 2 - Scene Awareness via Vision (Priority: P2)

The user is walking through an environment and the camera continuously identifies objects, people, and obstacles around them. The vision data feeds into the system's context so the AI can reference what it "sees" when responding to voice commands. For example, the user asks "What's in front of me?" and the system describes detected objects with estimated distances.

**Why this priority**: Vision is the primary perception channel that differentiates this from a standard voice assistant. It provides the environmental context that makes the system a true wearable companion. Depends on the voice loop (P1) to deliver responses.

**Independent Test**: Can be tested by pointing the camera at known objects and verifying the system detects them with correct labels, confidence scores, and depth estimates. Vision output can be validated independently through logged data even without voice.

**Acceptance Scenarios**:

1. **Given** the camera is connected and the system is running, **When** objects appear in the camera's field of view, **Then** the system detects and classifies them with labels and confidence scores.
2. **Given** the camera detects objects, **When** the stereo depth pipeline is active, **Then** each detected object includes an estimated distance from the user.
3. **Given** vision is producing detections, **When** the user asks a question about their surroundings via voice, **Then** the AI response incorporates current vision context (e.g., "I see a chair about 2 meters ahead").
4. **Given** an object moves through the frame, **When** it appears in consecutive frames, **Then** the system tracks it as the same object rather than creating duplicate detections.

---

### User Story 3 - Biometric Monitoring and Alerts (Priority: P3)

The user is wearing the heart rate strap and the system continuously monitors their physiological state. When significant changes occur — such as a heart rate spike during a stressful situation — the system can proactively alert the user or factor the biometric data into its responses. For example, if the user's heart rate spikes and the camera detects a crowded space, the system might suggest a calming technique.

**Why this priority**: Biometrics add a deeply personal dimension to the system, enabling it to respond to the user's internal state, not just external environment. However, it requires both voice (P1) and the orchestrator context system to deliver meaningful value.

**Independent Test**: Can be tested by wearing the heart rate strap, performing activities that raise and lower heart rate, and verifying the system correctly detects and logs HR changes and threshold crossings.

**Acceptance Scenarios**:

1. **Given** the Polar H10 is paired and connected, **When** the system starts, **Then** it begins receiving continuous heart rate and RR-interval data.
2. **Given** continuous HR data is flowing, **When** the heart rate changes by more than the configured threshold (default: 20 BPM increase within 60 seconds), **Then** the system flags a "heart rate spike" event.
3. **Given** a heart rate spike event occurs, **When** additional context is available (e.g., vision detects a crowd), **Then** the orchestrator triggers the configured compound rule response.
4. **Given** the heart rate strap disconnects unexpectedly, **When** the system detects the disconnection, **Then** it logs the event and continues operating without biometric data.

---

### User Story 4 - System Orchestration and Rule Engine (Priority: P4)

The system maintains a unified picture of the user's world — what they see, what they said, how their body is responding — and uses configurable rules to trigger proactive responses. The orchestrator coordinates all modules and exposes a local interface so new capabilities can be added without rewriting existing code.

**Why this priority**: The orchestrator is the glue that makes the modules work together as a coherent system. It depends on at least the voice module (P1) and ideally vision (P2) to have meaningful context to orchestrate.

**Independent Test**: Can be tested by simulating sensor inputs (mock vision detections, mock HR data, mock voice commands) and verifying the context object updates correctly and rules fire when conditions are met.

**Acceptance Scenarios**:

1. **Given** all available modules are running, **When** any module produces new data, **Then** the unified context object is updated within 100ms.
2. **Given** a rule is configured (e.g., "IF heart_rate_spike AND crowd_detected THEN suggest_calm"), **When** both conditions become true simultaneously, **Then** the rule fires and the configured action executes.
3. **Given** a module fails or disconnects, **When** the orchestrator detects the failure, **Then** it marks that module as inactive in the context and continues operating with remaining modules.
4. **Given** the system exposes a local interface, **When** a new module registers itself, **Then** it can read the context object and contribute data without modifying existing modules.

---

### Edge Cases

- What happens when the wake word is spoken but the user does not follow up with a command? The system MUST time out after a configurable silence period (default: 5 seconds) and return to passive listening.
- What happens when the camera produces detections faster than the orchestrator can process? The system MUST drop older frames rather than queuing indefinitely, keeping only the most recent detection snapshot.
- What happens when Bluetooth drops the heart rate strap connection mid-session? The system MUST log the disconnection, remove biometric data from the active context, and attempt reconnection at a configurable interval (default: every 30 seconds).
- What happens when two rules fire simultaneously with conflicting actions? The system MUST execute rules in priority order (lower number = higher priority) and skip conflicting lower-priority rules.
- What happens when a rule fires while the user is in an active voice interaction? The system MUST interrupt the current interaction and deliver the rule's action immediately. The interrupted voice interaction is not resumed.
- What happens when the system is booting and peripherals are not yet connected? The system MUST initialize modules in parallel where possible and begin operating as soon as any module is ready, without waiting for all modules.
- What happens when sensor data logging fills local storage? The system MUST monitor available disk space and rotate logs when usage exceeds a configurable threshold (default: 90% of allocated log partition).

## Requirements *(mandatory)*

### Functional Requirements

**Vision Module**:
- **FR-001**: System MUST detect and classify objects from the RGB camera stream, producing labels and confidence scores for each detection. Only detections meeting a configurable minimum confidence threshold (default: 50%) are included in the output stream.
- **FR-002**: System MUST estimate the depth/distance to each detected object using the stereo camera pair.
- **FR-003**: System MUST track detected objects across consecutive frames, assigning consistent identifiers to the same object.
- **FR-004**: System MUST run vision inference on the camera's onboard processor, not on the main system's GPU.
- **FR-005**: System MUST output a structured detection stream containing: object label, confidence score, bounding box coordinates, and depth estimate.

**Voice Interface Module**:
- **FR-006**: System MUST perform continuous wake-word detection without streaming audio to any external service.
- **FR-007**: System MUST capture voice commands after wake-word detection and transcribe them using an on-device speech-to-text model.
- **FR-008**: System MUST produce audio responses through bone conduction headphones connected via Bluetooth.
- **FR-009**: System MUST detect end-of-speech (silence timeout) and begin processing the captured command automatically.
- **FR-010**: System MUST route transcribed commands to the orchestrator for processing.

**Biometrics Module**:
- **FR-011**: System MUST connect to the heart rate strap via Bluetooth Low Energy and receive continuous heart rate data.
- **FR-012**: System MUST receive and expose RR-interval data alongside heart rate.
- **FR-013**: System MUST detect heart rate spikes and drops that exceed a configurable threshold.
- **FR-014**: System MUST expose biometric data to other modules through the orchestrator's context object.
- **FR-015**: System MUST attempt automatic reconnection when the heart rate strap disconnects.

**Orchestrator Module**:
- **FR-016**: System MUST maintain a unified context object representing current state from all active sensor modules.
- **FR-017**: System MUST support configurable rules that evaluate conditions on the context object and trigger pluggable actions (voice response, silent log, or custom action types registered at runtime).
- **FR-018**: System MUST expose a local interface that allows new modules to register, read context, and contribute data.
- **FR-019**: System MUST handle module failures gracefully — failure of one module MUST NOT affect the operation of other modules.
- **FR-020**: System MUST continue operating with reduced capabilities when any single module is unavailable.

**Cross-Cutting**:
- **FR-021**: System MUST log all sensor data locally with timestamps for later analysis.
- **FR-022**: System MUST complete boot and be fully operational within 90 seconds of power-on.
- **FR-023**: System MUST initialize modules independently so that early-ready modules can operate while others are still starting.

### Key Entities

- **Detection**: A single object detected by the vision system. Attributes: label, confidence score, bounding box (x, y, width, height), depth estimate, frame timestamp, tracking identifier.
- **VoiceCommand**: A captured and transcribed user utterance. Attributes: raw audio reference, transcribed text, timestamp, confidence score, triggered-by-wake-word flag.
- **BiometricReading**: A single heart rate and RR-interval sample. Attributes: heart rate (BPM), RR-interval (ms), timestamp, anomaly flag (spike/drop/normal).
- **ContextSnapshot**: The unified state of the world at a point in time. Attributes: active detections, last voice command, current biometric reading, active modules list, timestamp.
- **Rule**: A configurable trigger-action pair. Attributes: name, priority, list of conditions (referencing context fields), action type (voice/log/pluggable), action payload, enabled flag.
- **Action**: A pluggable output handler registered with the orchestrator. Built-in types: voice response (speak through headphones), log entry (silent write to sensor log). Future types (haptic, display) can be added by registering new action handlers without modifying the rule engine.
- **ModuleStatus**: The health state of a registered module. Attributes: module name, status (active/failed/initializing), last heartbeat timestamp, error message if failed.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The system is fully operational and accepting voice commands within 90 seconds of power-on.
- **SC-002**: Vision detections are produced at a minimum of 15 frames per second during normal operation.
- **SC-003**: Wake-word detection activates the voice capture pipeline within 500ms of the wake word being spoken.
- **SC-004**: End-to-end voice interaction (wake word to audio response) completes within 5 seconds for a typical command.
- **SC-005**: Heart rate data is received and available in the context object within 1 second of the strap transmitting it.
- **SC-006**: The system continues operating without interruption when any single module (vision, voice, or biometrics) fails or disconnects.
- **SC-007**: All sensor data (detections, voice commands, biometric readings) is logged with timestamps accurate to 100ms.
- **SC-008**: Rules evaluate and fire within 200ms of their conditions becoming true in the context object.
- **SC-009**: A new module can register with the orchestrator and begin reading context data without any changes to existing module code.
- **SC-010**: The system operates fully offline — no internet connectivity required for any core function.

## Assumptions

- The system is designed for a single user (the wearer). Multi-user scenarios are out of scope.
- The Jetson Orin Nano Super is the sole compute platform. No companion phone or cloud server is required for core operation.
- The OAK-D Lite camera is the only vision sensor. Additional cameras are out of scope for this version.
- The Polar H10 is the only biometric sensor. Additional wearables (SpO2, EEG, galvanic skin response) are out of scope for this version.
- The system operates on wall power (140W charger) or a sufficiently large portable battery. Power management and battery-optimized modes are out of scope.
- The wake word is a single fixed phrase configured at deployment time. Dynamic wake-word training is out of scope.
- The rule engine supports simple boolean logic (AND/OR conditions on context fields). Complex temporal logic (e.g., "heart rate has been elevated for 10 minutes") is out of scope for the initial version.
- Audio output uses bone conduction headphones exclusively. Speaker output, screen-based responses, or haptic feedback are out of scope.
- Sensor data logging uses local flat files. A structured database for historical analysis is a future enhancement.
- The local interface exposed by the orchestrator is used by co-located modules on the same device, not by remote clients over a network.
