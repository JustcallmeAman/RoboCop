# Quickstart: Wearable AI Cyberdeck System

## Prerequisites

- NVIDIA Jetson Orin Nano Super with JetPack 6.x (Ubuntu 22.04)
- OAK-D Lite camera connected via USB
- ReSpeaker XVF3800 microphone array connected via USB
- Shokz OpenRun Pro 2 paired via Bluetooth
- Polar H10 heart rate strap paired via Bluetooth
- Ollama installed with qwen2.5:3b model pulled
- PipeWire audio server running
- uv installed (`curl -LsSf https://astral.sh/uv/install.sh | sh`)

## Install

```bash
cd ~/RoboCop
uv sync
```

## Configure

Edit `config.yml` at the repo root:

```yaml
vision:
  confidence_threshold: 0.50
  model: mobilenet-ssd
  fps_target: 15

voice:
  wake_word_model: hey_jarvis
  wake_word_threshold: 0.5
  silence_timeout_s: 3.0
  stt_model: small
  stt_language: en
  tts_voice: en_GB-alba-medium
  tts_voice_path: /home/z/.local/share/piper_voices/

biometrics:
  polar_h10_address: "00:00:00:00:00:00"  # Replace with your device MAC
  hr_spike_threshold_bpm: 20
  hr_spike_window_s: 60
  reconnect_interval_s: 30

orchestrator:
  api_host: "127.0.0.1"
  api_port: 8000

rules:
  - name: stress_in_crowd
    priority: 1
    conditions:
      - field: biometrics.anomaly
        operator: eq
        value: SPIKE
      - field: detections
        operator: contains
        value: person
    action_type: voice
    action_payload:
      text: "I notice your heart rate is elevated and there are people around. Try a slow deep breath."
    enabled: true

logging:
  directory: /home/z/robocop-logs
  format: jsonl
  rotation_threshold_percent: 90
```

## Run

```bash
cd ~/RoboCop
uv run python src/agent_loop.py
```

The system will:
1. Load config.yml
2. Initialize all modules in parallel
3. Start the FastAPI server on localhost:8000
4. Begin listening for the wake word

## Verify

**Check system health**:
```bash
curl http://127.0.0.1:8000/health
```

**View live context**:
```bash
curl http://127.0.0.1:8000/context
```

**Check module status**:
```bash
curl http://127.0.0.1:8000/modules
```

**Test voice loop**:
Say the wake word, then ask a question. You should hear a response in the headphones within 5 seconds.

**Test vision**:
Point the camera at an object and run:
```bash
curl http://127.0.0.1:8000/context | python3 -m json.tool | grep label
```

**Test biometrics**:
Wear the Polar H10 and check:
```bash
curl http://127.0.0.1:8000/context | python3 -m json.tool | grep heart_rate
```

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| "Module vision FAILED" | Check OAK-D Lite USB connection. Verify with `lsusb`. Check udev rules at `/etc/udev/rules.d/80-movidius.rules`. |
| "Module biometrics FAILED" | Verify Polar H10 is powered on and in range. Check BLE with `bluetoothctl devices`. Update MAC in config.yml. |
| No audio from headphones | Verify Shokz are connected: `pactl list sinks short`. Start PipeWire: `pipewire &; pipewire-media-session &; pipewire-pulse &` |
| Wake word not detected | Check ReSpeaker with `arecord -l`. If silent, unplug/replug USB to re-init XVF3800 DSP. |
| High memory usage | Run `tegrastats` to check. Ensure desktop GUI is disabled: `sudo systemctl set-default multi-user.target` |
| Slow response | Check with `curl http://127.0.0.1:8000/health`. Verify Ollama is running: `systemctl status ollama`. Check temperature: above 80C causes throttling. |
