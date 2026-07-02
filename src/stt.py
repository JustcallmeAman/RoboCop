"""
RoboCop Speech-to-Text

Handles mic recording, silence detection, and Whisper transcription.
Supports both arecord (legacy) and PyAudio recording.
"""

import subprocess
import struct
import wave
import tempfile
import os

import pyaudio
import numpy as np

from config import (
    SAMPLE_RATE, RECORD_SECONDS, CHANNELS,
    SILENCE_THRESHOLD, WHISPER_MODEL, WHISPER_DEVICE, WHISPER_COMPUTE,
    detect_mic_device,
)

_whisper_model = None
_mic_device = None
_pyaudio_device_index = None

CHUNK_SAMPLES = 1024


def _find_respeaker_index():
    """Find the PyAudio device index for the ReSpeaker mic array."""
    p = pyaudio.PyAudio()
    try:
        for i in range(p.get_device_count()):
            info = p.get_device_info_by_index(i)
            name = info.get('name', '').lower()
            if info['maxInputChannels'] > 0 and ('xvf3800' in name or 'respeaker' in name):
                return i
    finally:
        p.terminate()
    return None


def init():
    """Load Whisper model and detect microphone.

    Call this AFTER warming up Ollama — on the Jetson, Ollama needs to
    grab its contiguous GPU memory block before other models load.
    """
    global _whisper_model, _mic_device, _pyaudio_device_index

    _mic_device = detect_mic_device()
    _pyaudio_device_index = _find_respeaker_index()

    print('Loading Whisper model...')
    from faster_whisper import WhisperModel
    _whisper_model = WhisperModel(WHISPER_MODEL, device=WHISPER_DEVICE, compute_type=WHISPER_COMPUTE)
    print('Whisper ready.')


def record_pyaudio(seconds=RECORD_SECONDS):
    """Record audio via PyAudio and return the file path.

    Uses the default input device (which PyAudio picks up from the
    ALSA/PipeWire config). Caller is responsible for deleting the file.
    """
    audio = pyaudio.PyAudio()
    stream = audio.open(
        format=pyaudio.paInt16,
        channels=CHANNELS,
        rate=SAMPLE_RATE,
        input=True,
        input_device_index=_pyaudio_device_index,
        frames_per_buffer=CHUNK_SAMPLES,
    )

    frames = []
    for _ in range(0, int(SAMPLE_RATE / CHUNK_SAMPLES * seconds)):
        data = stream.read(CHUNK_SAMPLES, exception_on_overflow=False)
        frames.append(data)

    stream.stop_stream()
    stream.close()
    audio.terminate()

    tmp = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
    tmp.close()

    with wave.open(tmp.name, 'wb') as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b''.join(frames))

    return tmp.name


def record(seconds=RECORD_SECONDS):
    """Record audio from the ReSpeaker via arecord and return the file path.

    Caller is responsible for deleting the file when done.
    """
    tmp = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
    tmp.close()

    subprocess.run([
        'arecord', '-D', _mic_device,
        '-f', 'S16_LE', '-r', str(SAMPLE_RATE),
        '-c', str(CHANNELS), '-d', str(seconds),
        '-q', tmp.name
    ], check=True)

    return tmp.name


def is_speech(filepath):
    """Check if an audio file contains speech by measuring RMS energy.

    Whisper hallucinates on near-silence — it'll confidently transcribe
    "You" or "Thank you" from pure noise. Checking energy first avoids
    wasting time on empty audio and prevents ghost transcriptions.
    """
    with open(filepath, 'rb') as f:
        f.seek(44)
        raw = f.read()

    if len(raw) < 2:
        return False

    n_samples = len(raw) // 2
    samples = struct.unpack(f'<{n_samples}h', raw[:n_samples * 2])
    rms = (sum(s * s for s in samples) / n_samples) ** 0.5

    return rms > SILENCE_THRESHOLD


def transcribe(filepath):
    """Transcribe an audio file using Whisper."""
    segments, _ = _whisper_model.transcribe(filepath)
    return ' '.join(seg.text for seg in segments).strip()


def listen():
    """Record audio, check for speech, and transcribe.

    Returns the transcribed text, or None if silence was detected.
    """
    audio_path = record_pyaudio()
    try:
        if not is_speech(audio_path):
            return None
        return transcribe(audio_path) or None
    finally:
        os.unlink(audio_path)
