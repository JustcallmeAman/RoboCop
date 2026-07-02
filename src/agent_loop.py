#!/usr/bin/env python3
"""
RoboCop Agent Loop

Say the wake word once to start a conversation. RoboCop listens, sees,
thinks, and responds in your ear. Keeps listening until you go quiet.

Press Ctrl+C to exit.
"""

import sys
import os
import time
import json
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import llm
import stt
import tts
import wakeword
from config import WAKE_WORD_MODEL

MAX_SILENCE_ROUNDS = 3

DASHBOARD_URL = 'http://127.0.0.1:8080'


def _post_transcript(event_type, text, **extra):
    """Post a transcript event to the dashboard server."""
    event = {'type': event_type, 'text': text, 'timestamp': time.time()}
    event.update(extra)
    try:
        data = json.dumps(event).encode()
        req = urllib.request.Request(
            f'{DASHBOARD_URL}/api/transcript',
            data=data,
            headers={'Content-Type': 'application/json'},
        )
        urllib.request.urlopen(req, timeout=1).close()
    except Exception:
        pass


def get_detections():
    """Grab current detections from the vision stream as context for the LLM."""
    try:
        req = urllib.request.urlopen(f'{DASHBOARD_URL}/api/detections', timeout=1)
        data = json.loads(req.read())
        req.close()
        if not data:
            return None
        parts = []
        for det in data:
            parts.append(f"{det['label']} ({det['confidence']:.0%})")
        return 'I can see: ' + ', '.join(parts) + '.'
    except Exception:
        return None


# ============================================================
# Initialize — ORDER MATTERS for GPU memory
# ============================================================

llm.init()        # 1. Reserve GPU memory for Qwen 2.5 3B
stt.init()        # 2. Load Whisper (CPU)
tts.init()        # 3. Load Piper voice (CPU)
# Vision is handled by vision_stream.py — don't init here
wakeword.init()   # 4. Open mic stream for wake word (CPU, ~5%)

wake_phrase = WAKE_WORD_MODEL.replace('_', ' ')

print()
print('=' * 50)
print(f'  RoboCop — say "{wake_phrase}" to start talking')
print('  I\'ll keep listening until you go quiet.')
print('  Press Ctrl+C to exit.')
print('=' * 50)
print()

# ============================================================
# Main loop
# ============================================================

try:
    while True:
        print(f'Waiting for "{wake_phrase}"...')
        wakeword.wait_for_wakeword()
        print('Wake word detected!')

        wakeword.pause()

        _post_transcript('status', 'Wake word detected — listening')
        tts.speak('Yes?')

        silence_count = 0

        while silence_count < MAX_SILENCE_ROUNDS:
            print('Listening...')
            user_text = stt.listen()

            if not user_text:
                silence_count += 1
                if silence_count < MAX_SILENCE_ROUNDS:
                    print(f'(silence {silence_count}/{MAX_SILENCE_ROUNDS})')
                continue

            silence_count = 0
            print(f'You: {user_text}')
            _post_transcript('user', user_text)

            scene = get_detections()
            prompt = user_text
            if scene:
                prompt = f'[Context: {scene}]\n\n{user_text}'

            print('Thinking...')
            _post_transcript('status', 'Thinking...')
            start = time.time()
            response_text = llm.ask(prompt)
            elapsed = time.time() - start
            print(f'RoboCop: {response_text}')
            print(f'({elapsed:.1f}s)')
            _post_transcript('robocop', response_text, elapsed=elapsed)

            tts.speak(response_text)
            print()

        print('(Going back to sleep — say the wake word to talk again)')
        _post_transcript('status', 'Going back to sleep')
        print()

        wakeword.resume()

except KeyboardInterrupt:
    print()
    wakeword.stop()
    print('RoboCop signing off. Take care, Z.')
