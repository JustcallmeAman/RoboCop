#!/usr/bin/env python3
"""
RoboCop Agent Loop

Say the wake word, then speak your command. RoboCop listens, sees,
thinks, and responds in your ear.

Press Ctrl+C to exit.
"""

import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import llm
import stt
import tts
import vision
import wakeword
from config import WAKE_WORD_MODEL

# ============================================================
# Initialize — ORDER MATTERS for GPU memory
# ============================================================
# Ollama needs a large contiguous GPU block. Load it first while
# memory is clean. Everything else runs on CPU or on-camera.

llm.init()        # 1. Reserve GPU memory for Qwen 2.5 3B
stt.init()        # 2. Load Whisper (CPU)
tts.init()        # 3. Load Piper voice (CPU)
vision.init()     # 4. Start OAK-D Lite (runs on-camera)
wakeword.init()   # 5. Open mic stream for wake word (CPU, ~5%)

wake_phrase = WAKE_WORD_MODEL.replace('_', ' ')

print()
print('=' * 50)
print(f'  RoboCop — say "{wake_phrase}" to talk')
print('  I can hear you and see through the OAK-D Lite.')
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

        # Play a short beep so Z knows we're listening
        tts.speak('Yes?')

        print('Listening... (speak now)')
        user_text = stt.listen()

        if not user_text:
            print('(didn\'t catch that)')
            print()
            continue

        print(f'You: {user_text}')

        scene = vision.describe_scene(duration=0.5)
        if scene:
            print(f'[Camera: {scene}]')

        print('Thinking...')
        start = time.time()
        context = user_text
        if scene:
            context = f'[You can currently see: {scene}] {user_text}'
        response_text = llm.ask(context)
        elapsed = time.time() - start
        print(f'RoboCop: {response_text}')
        print(f'({elapsed:.1f}s)')

        tts.speak(response_text)
        print()

except KeyboardInterrupt:
    print()
    wakeword.stop()
    vision.stop()
    print('RoboCop signing off. Take care, Z.')
