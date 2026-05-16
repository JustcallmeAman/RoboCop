"""
RoboCop Wake Word Detection

Continuously listens for the wake word using OpenWakeWord.
Runs on CPU with minimal overhead (~5% on Jetson).
"""

import pyaudio
import numpy as np
from openwakeword.model import Model

from config import (
    SAMPLE_RATE, WAKE_WORD_MODEL, WAKE_WORD_THRESHOLD,
)

_model = None
_audio = None
_stream = None

CHUNK_SAMPLES = 1280  # 80ms at 16kHz — what openwakeword expects


def init():
    """Load the wake word model and open the mic stream."""
    global _model, _audio, _stream

    print('Loading wake word model...')
    _model = Model(
        wakeword_models=[WAKE_WORD_MODEL],
        inference_framework='tflite',
    )
    print(f'Wake word ready (say "{WAKE_WORD_MODEL.replace("_", " ")}").')

    _audio = pyaudio.PyAudio()
    _stream = _audio.open(
        format=pyaudio.paInt16,
        channels=1,
        rate=SAMPLE_RATE,
        input=True,
        frames_per_buffer=CHUNK_SAMPLES,
    )


def wait_for_wakeword():
    """Block until the wake word is detected.

    Returns the wake word name that was detected.
    """
    _model.reset()

    while True:
        audio_chunk = _stream.read(CHUNK_SAMPLES, exception_on_overflow=False)
        audio_array = np.frombuffer(audio_chunk, dtype=np.int16)

        scores = _model.predict(audio_array)

        for model_name, score in scores.items():
            if score > WAKE_WORD_THRESHOLD:
                _model.reset()
                return model_name


def stop():
    """Clean up audio resources."""
    global _stream, _audio
    if _stream:
        _stream.stop_stream()
        _stream.close()
        _stream = None
    if _audio:
        _audio.terminate()
        _audio = None
