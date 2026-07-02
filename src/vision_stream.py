"""
RoboCop Dashboard & Vision Stream

Live MJPEG stream from the OAK-D Lite with detection bounding boxes,
plus a real-time transcript feed from the agent loop.

Dashboard: http://<jetson-ip>:8080
"""

import depthai as dai
import cv2
import json
import time
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler

from config import (
    DETECTION_ARCHIVE_PATH, DETECTION_CONFIDENCE,
    CAMERA_PREVIEW_SIZE, DETECTION_LABELS,
)

STREAM_PORT = 8080
DISPLAY_SIZE = (480, 480)

_latest_frame = None
_frame_lock = threading.Lock()

COLORS = [
    (0, 255, 0), (255, 0, 0), (0, 0, 255), (255, 255, 0),
    (255, 0, 255), (0, 255, 255), (128, 255, 0), (255, 128, 0),
]

# ============================================================
# Transcript state (thread-safe)
# ============================================================

_transcript = []
_transcript_lock = threading.Lock()
_transcript_seq = 0
_sse_clients = []
_sse_clients_lock = threading.Lock()

# Latest detections for the /api/detections endpoint
_latest_detections = []
_detections_lock = threading.Lock()


def _push_sse(event_data):
    """Push an SSE event to all connected clients."""
    msg = f"data: {json.dumps(event_data)}\n\n"
    with _sse_clients_lock:
        dead = []
        for client in _sse_clients:
            try:
                client['queue'].append(msg)
                client['event'].set()
            except Exception:
                dead.append(client)
        for client in dead:
            _sse_clients.remove(client)


def add_transcript_event(event):
    """Add a transcript event and notify SSE clients."""
    global _transcript_seq
    with _transcript_lock:
        _transcript_seq += 1
        event['seq'] = _transcript_seq
        _transcript.append(event)
        if len(_transcript) > 500:
            _transcript[:] = _transcript[-500:]
    _push_sse(event)


# ============================================================
# Camera pipeline
# ============================================================

def _camera_loop():
    """Run the detection pipeline and update the latest frame."""
    global _latest_frame

    pipeline = dai.Pipeline()

    cam = pipeline.create(dai.node.Camera)
    cam.build()

    rgb_out = cam.requestOutput(CAMERA_PREVIEW_SIZE, type=dai.ImgFrame.Type.BGR888p)
    nn_out = cam.requestOutput(CAMERA_PREVIEW_SIZE, type=dai.ImgFrame.Type.BGR888p)

    nn = pipeline.create(dai.node.DetectionNetwork)
    nn.setNNArchive(dai.NNArchive(DETECTION_ARCHIVE_PATH))
    nn.setConfidenceThreshold(DETECTION_CONFIDENCE)

    nn_out.link(nn.input)

    rgb_queue = rgb_out.createOutputQueue(maxSize=2, blocking=False)
    det_queue = nn.out.createOutputQueue(maxSize=2, blocking=False)

    pipeline.start()
    print('Camera pipeline started.')

    latest_dets = []

    while True:
        det_msg = det_queue.tryGet()
        if det_msg is not None:
            latest_dets = det_msg.detections
            det_list = []
            for det in latest_dets:
                label_idx = det.label
                label = DETECTION_LABELS[label_idx] if label_idx < len(DETECTION_LABELS) else f'class_{label_idx}'
                if label == 'background':
                    continue
                det_list.append({
                    'label': label,
                    'confidence': round(det.confidence, 2),
                    'bbox': {
                        'x_min': round(det.xmin, 3),
                        'y_min': round(det.ymin, 3),
                        'x_max': round(det.xmax, 3),
                        'y_max': round(det.ymax, 3),
                    },
                })
            with _detections_lock:
                global _latest_detections
                _latest_detections = det_list

        frame_msg = rgb_queue.get()
        frame = frame_msg.getCvFrame()

        h, w = frame.shape[:2]
        for det in latest_dets:
            label_idx = det.label
            label = DETECTION_LABELS[label_idx] if label_idx < len(DETECTION_LABELS) else f'class_{label_idx}'
            if label == 'background':
                continue
            color = COLORS[label_idx % len(COLORS)]

            x1 = int(det.xmin * w)
            y1 = int(det.ymin * h)
            x2 = int(det.xmax * w)
            y2 = int(det.ymax * h)

            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            text = f'{label} {det.confidence:.0%}'
            cv2.putText(frame, text, (x1, y1 - 8),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

        frame = cv2.resize(frame, DISPLAY_SIZE)
        with _frame_lock:
            _latest_frame = frame


# ============================================================
# Dashboard HTML
# ============================================================

DASHBOARD_HTML = b'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RoboCop</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    background: #0a0a0f;
    color: #e0e0e0;
    font-family: 'SF Mono', 'Fira Code', 'Cascadia Code', monospace;
    height: 100vh;
    overflow: hidden;
  }

  .header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 8px 20px;
    background: #111118;
    border-bottom: 1px solid #1a1a2e;
    height: 42px;
  }
  .header-left {
    display: flex;
    align-items: center;
    gap: 16px;
  }
  .header h1 {
    font-size: 15px;
    font-weight: 600;
    color: #00ff9d;
    letter-spacing: 2px;
  }
  .header-stats {
    display: flex;
    align-items: center;
    gap: 14px;
    font-size: 11px;
    color: #444;
  }
  .header-stats span { white-space: nowrap; }
  .stat-val { color: #666; }
  .header-right {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .conn-dot {
    width: 6px; height: 6px;
    border-radius: 50%;
    background: #333;
    transition: background 0.3s;
  }
  .conn-dot.ok { background: #00ff9d; }
  .conn-dot.err { background: #ff4444; }
  .status-badge {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 11px;
    color: #888;
  }
  .status-dot {
    width: 8px; height: 8px;
    border-radius: 50%;
    background: #333;
    transition: background 0.3s;
  }
  .status-dot.active { background: #00ff9d; box-shadow: 0 0 6px #00ff9d; }
  .status-dot.listening { background: #ff9d00; box-shadow: 0 0 6px #ff9d00; }
  .status-dot.thinking { background: #9d00ff; box-shadow: 0 0 6px #9d00ff; animation: pulse 1s infinite; }
  @keyframes pulse { 50% { opacity: 0.5; } }

  .main {
    display: flex;
    height: calc(100vh - 42px);
  }

  .camera-panel {
    flex: 0 0 auto;
    display: flex;
    align-items: center;
    justify-content: center;
    background: #000;
    padding: 12px;
  }
  .camera-panel img {
    max-height: 100%;
    max-width: 100%;
    object-fit: contain;
    border-radius: 6px;
    border: 1px solid #1a1a2e;
  }

  .transcript-panel {
    flex: 1;
    display: flex;
    flex-direction: column;
    border-left: 1px solid #1a1a2e;
    min-width: 0;
    min-height: 0;
  }
  .transcript-toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 6px 16px;
    background: #0d0d14;
    border-bottom: 1px solid #1a1a2e;
    flex-shrink: 0;
  }
  .toolbar-left {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .toolbar-label {
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 1.5px;
    color: #555;
  }
  .toolbar-right {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .tb-btn {
    background: #1a1a2e;
    color: #666;
    border: 1px solid #252540;
    border-radius: 4px;
    padding: 3px 10px;
    font-size: 10px;
    font-family: inherit;
    cursor: pointer;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    transition: all 0.15s;
  }
  .tb-btn:hover { background: #252540; color: #aaa; border-color: #333; }
  .tb-btn.active { background: #1a2e1a; color: #00ff9d; border-color: #00ff9d40; }
  .tb-btn.danger:hover { background: #2e1a1a; color: #ff6666; border-color: #ff444440; }

  .transcript-body {
    flex: 1;
    overflow-y: auto;
    padding: 12px 16px;
    min-height: 0;
  }
  .transcript-body::-webkit-scrollbar { width: 4px; }
  .transcript-body::-webkit-scrollbar-track { background: transparent; }
  .transcript-body::-webkit-scrollbar-thumb { background: #333; border-radius: 2px; }

  .jump-bottom {
    position: absolute;
    bottom: 16px;
    right: 24px;
    background: #1a1a2e;
    color: #888;
    border: 1px solid #252540;
    border-radius: 16px;
    padding: 5px 14px;
    font-size: 11px;
    font-family: inherit;
    cursor: pointer;
    display: none;
    transition: all 0.15s;
    z-index: 10;
  }
  .jump-bottom:hover { background: #252540; color: #ccc; }
  .jump-bottom.visible { display: block; }

  .transcript-wrap {
    position: relative;
    flex: 1;
    display: flex;
    flex-direction: column;
    min-height: 0;
  }

  .msg {
    margin-bottom: 12px;
    animation: fadeIn 0.3s ease;
  }
  @keyframes fadeIn { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }

  .msg-meta {
    font-size: 10px;
    color: #444;
    margin-bottom: 2px;
  }
  .msg-text {
    font-size: 14px;
    line-height: 1.5;
    padding: 8px 12px;
    border-radius: 8px;
    max-width: 95%;
    word-wrap: break-word;
  }

  .msg.user .msg-text {
    background: #1a1a2e;
    color: #e0e0e0;
    border-left: 3px solid #00ff9d;
  }
  .msg.robocop .msg-text {
    background: #0f1a2e;
    color: #c0d0ff;
    border-left: 3px solid #5577ff;
  }
  .msg.system .msg-text {
    background: transparent;
    color: #555;
    font-size: 12px;
    font-style: italic;
    padding: 4px 12px;
    border-left: 2px solid #333;
  }

  .msg .label {
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 1px;
    margin-bottom: 3px;
  }
  .msg.user .label { color: #00ff9d; }
  .msg.robocop .label { color: #5577ff; }

  .elapsed {
    font-size: 10px;
    color: #444;
    margin-top: 2px;
  }

  .empty-state {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    height: 100%;
    color: #333;
    text-align: center;
    gap: 12px;
  }
  .empty-state .hint {
    font-size: 13px;
    color: #444;
  }

  @media (max-width: 800px) {
    .main { flex-direction: column; }
    .camera-panel { flex: 0 0 40vh; }
    .transcript-panel { border-left: none; border-top: 1px solid #1a1a2e; }
    .header-stats { display: none; }
  }
</style>
</head>
<body>

<div class="header">
  <div class="header-left">
    <h1>ROBOCOP</h1>
    <div class="header-stats">
      <span><span class="stat-val" id="msg-count">0</span> msgs</span>
      <span id="uptime-display"></span>
    </div>
  </div>
  <div class="header-right">
    <span class="conn-dot" id="conn-dot" title="SSE connection"></span>
    <div class="status-badge">
      <span id="status-text">IDLE</span>
      <span class="status-dot" id="status-dot"></span>
    </div>
  </div>
</div>

<div class="main">
  <div class="camera-panel">
    <img src="/stream" alt="Camera">
  </div>
  <div class="transcript-panel">
    <div class="transcript-toolbar">
      <div class="toolbar-left">
        <span class="toolbar-label">Transcript</span>
      </div>
      <div class="toolbar-right">
        <button class="tb-btn active" id="btn-autoscroll" onclick="toggleAutoScroll()" title="Auto-scroll to latest">Auto-scroll</button>
        <button class="tb-btn danger" id="btn-clear" onclick="clearTranscript()" title="Clear transcript">Clear</button>
      </div>
    </div>
    <div class="transcript-wrap">
      <div class="transcript-body" id="transcript">
        <div class="empty-state" id="empty-state">
          <div style="font-size: 28px; opacity: 0.3;">&#127908;</div>
          <div class="hint">Say &ldquo;hey jarvis&rdquo; to start talking</div>
        </div>
      </div>
      <button class="jump-bottom" id="jump-btn" onclick="jumpToBottom()">&#8595; New messages</button>
    </div>
  </div>
</div>

<script>
const body = document.getElementById('transcript');
const emptyState = document.getElementById('empty-state');
const statusText = document.getElementById('status-text');
const statusDot = document.getElementById('status-dot');
const connDot = document.getElementById('conn-dot');
const msgCount = document.getElementById('msg-count');
const uptimeEl = document.getElementById('uptime-display');
const jumpBtn = document.getElementById('jump-btn');
const autoScrollBtn = document.getElementById('btn-autoscroll');

let hasMessages = false;
let messageTotal = 0;
let autoScroll = true;
let firstTimestamp = null;
let uptimeInterval = null;
let pendingWhileScrolledUp = 0;

function setStatus(type, text) {
  statusText.textContent = text;
  statusDot.className = 'status-dot';
  if (type === 'listening') statusDot.classList.add('listening');
  else if (type === 'thinking') statusDot.classList.add('thinking');
  else if (type === 'active') statusDot.classList.add('active');
}

function setConnected(ok) {
  connDot.className = 'conn-dot ' + (ok ? 'ok' : 'err');
  connDot.title = ok ? 'Connected' : 'Disconnected - reconnecting...';
}

function toggleAutoScroll() {
  autoScroll = !autoScroll;
  autoScrollBtn.classList.toggle('active', autoScroll);
  if (autoScroll) jumpToBottom();
}

function jumpToBottom() {
  body.scrollTop = body.scrollHeight;
  pendingWhileScrolledUp = 0;
  jumpBtn.classList.remove('visible');
  jumpBtn.textContent = '\\u2193 New messages';
  if (!autoScroll) { autoScroll = true; autoScrollBtn.classList.add('active'); }
}

body.addEventListener('scroll', function() {
  var atBottom = body.scrollHeight - body.scrollTop - body.clientHeight < 60;
  if (atBottom) {
    pendingWhileScrolledUp = 0;
    jumpBtn.classList.remove('visible');
    if (!autoScroll) { autoScroll = true; autoScrollBtn.classList.add('active'); }
  } else if (autoScroll) {
    autoScroll = false;
    autoScrollBtn.classList.remove('active');
  }
});

function startUptime(ts) {
  if (firstTimestamp) return;
  firstTimestamp = ts;
  uptimeInterval = setInterval(function() {
    var s = Math.floor(Date.now() / 1000 - firstTimestamp);
    var m = Math.floor(s / 60); s = s % 60;
    var h = Math.floor(m / 60); m = m % 60;
    uptimeEl.innerHTML = '<span class="stat-val">' +
      (h ? h + 'h ' : '') + m + 'm ' + s + 's</span> uptime';
  }, 1000);
}

function clearTranscript() {
  fetch('/api/transcript', {method: 'DELETE'});
  while (body.firstChild) body.removeChild(body.firstChild);
  hasMessages = false;
  messageTotal = 0;
  msgCount.textContent = '0';
  firstTimestamp = null;
  if (uptimeInterval) { clearInterval(uptimeInterval); uptimeInterval = null; }
  uptimeEl.textContent = '';
  pendingWhileScrolledUp = 0;
  jumpBtn.classList.remove('visible');
  setStatus('', 'IDLE');
  var es = document.createElement('div');
  es.id = 'empty-state';
  es.className = 'empty-state';
  es.innerHTML = '<div style="font-size:28px;opacity:0.3">&#127908;</div>'
    + '<div class="hint">Say \\u201chey jarvis\\u201d to start talking</div>';
  body.appendChild(es);
}

function addMessage(ev) {
  if (!hasMessages) {
    var es = document.getElementById('empty-state');
    if (es) es.remove();
    hasMessages = true;
  }

  var type = ev.type;
  var div = document.createElement('div');

  if (type === 'user') {
    messageTotal++;
    div.className = 'msg user';
    div.innerHTML = '<div class="label">You</div>'
      + '<div class="msg-text">' + escHtml(ev.text) + '</div>'
      + '<div class="msg-meta">' + fmtTime(ev.timestamp) + '</div>';
    setStatus('listening', 'LISTENING');
  } else if (type === 'robocop') {
    messageTotal++;
    var extra = ev.elapsed ? ' <span class="elapsed">(' + ev.elapsed.toFixed(1) + 's)</span>' : '';
    div.className = 'msg robocop';
    div.innerHTML = '<div class="label">RoboCop</div>'
      + '<div class="msg-text">' + escHtml(ev.text) + extra + '</div>'
      + '<div class="msg-meta">' + fmtTime(ev.timestamp) + '</div>';
    setStatus('active', 'SPEAKING');
  } else if (type === 'status') {
    div.className = 'msg system';
    div.innerHTML = '<div class="msg-text">' + escHtml(ev.text) + '</div>';
    var t = ev.text.toLowerCase();
    if (t.includes('wake word')) setStatus('active', 'AWAKE');
    else if (t.includes('listening')) setStatus('listening', 'LISTENING');
    else if (t.includes('thinking')) setStatus('thinking', 'THINKING');
    else if (t.includes('sleep')) setStatus('', 'IDLE');
  } else {
    return;
  }

  msgCount.textContent = messageTotal;
  if (ev.timestamp) startUptime(ev.timestamp);

  body.appendChild(div);

  if (autoScroll) {
    body.scrollTop = body.scrollHeight;
  } else {
    pendingWhileScrolledUp++;
    jumpBtn.textContent = '\\u2193 ' + pendingWhileScrolledUp + ' new';
    jumpBtn.classList.add('visible');
  }
}

function escHtml(s) {
  var d = document.createElement('div');
  d.textContent = s;
  return d.innerHTML;
}

function fmtTime(ts) {
  if (!ts) return '';
  var d = new Date(ts * 1000);
  return d.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit', second: '2-digit'});
}

function connect() {
  var es = new EventSource('/api/transcript/stream');
  setConnected(false);
  es.onopen = function() { setConnected(true); };
  es.onmessage = function(e) {
    try { addMessage(JSON.parse(e.data)); } catch(err) { console.error(err); }
  };
  es.onerror = function() {
    setConnected(false);
    es.close();
    setTimeout(connect, 2000);
  };
}

fetch('/api/transcript').then(function(r) { return r.json(); }).then(function(events) {
  events.forEach(addMessage);
  connect();
}).catch(function() { connect(); });
</script>

</body>
</html>
'''


# ============================================================
# HTTP handler
# ============================================================

class StreamHandler(BaseHTTPRequestHandler):

    def do_GET(self):
        if self.path == '/':
            self._serve_dashboard()
        elif self.path == '/stream':
            self._serve_mjpeg()
        elif self.path == '/snapshot':
            self._serve_snapshot()
        elif self.path == '/api/transcript':
            self._serve_transcript_json()
        elif self.path == '/api/transcript/stream':
            self._serve_transcript_sse()
        elif self.path == '/api/detections':
            self._serve_detections()
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path == '/api/transcript':
            self._handle_transcript_post()
        else:
            self.send_error(404)

    def do_DELETE(self):
        if self.path == '/api/transcript':
            self._handle_transcript_clear()
        else:
            self.send_error(404)

    def _serve_dashboard(self):
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.end_headers()
        self.wfile.write(DASHBOARD_HTML)

    def _serve_mjpeg(self):
        self.send_response(200)
        self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
        self.end_headers()
        while True:
            with _frame_lock:
                frame = _latest_frame
            if frame is None:
                time.sleep(0.05)
                continue
            _, jpeg = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            try:
                self.wfile.write(b'--frame\r\n')
                self.wfile.write(b'Content-Type: image/jpeg\r\n\r\n')
                self.wfile.write(jpeg.tobytes())
                self.wfile.write(b'\r\n')
            except BrokenPipeError:
                break
            time.sleep(0.1)

    def _serve_snapshot(self):
        with _frame_lock:
            frame = _latest_frame
        if frame is None:
            self.send_error(503, 'No frame yet')
            return
        _, jpeg = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        self.send_response(200)
        self.send_header('Content-Type', 'image/jpeg')
        self.end_headers()
        self.wfile.write(jpeg.tobytes())

    def _serve_transcript_json(self):
        with _transcript_lock:
            data = list(_transcript)
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def _serve_transcript_sse(self):
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('Connection', 'keep-alive')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()

        client = {'queue': [], 'event': threading.Event()}
        with _sse_clients_lock:
            _sse_clients.append(client)
        try:
            keepalive_counter = 0
            while True:
                client['event'].wait(timeout=5)
                client['event'].clear()
                while client['queue']:
                    msg = client['queue'].pop(0)
                    try:
                        self.wfile.write(msg.encode())
                    except (BrokenPipeError, ConnectionResetError):
                        return
                try:
                    keepalive_counter += 1
                    if keepalive_counter >= 6:
                        self.wfile.write(b": keepalive\n\n")
                        keepalive_counter = 0
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    return
        finally:
            with _sse_clients_lock:
                if client in _sse_clients:
                    _sse_clients.remove(client)

    def _serve_detections(self):
        with _detections_lock:
            data = list(_latest_detections)
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def _handle_transcript_post(self):
        length = int(self.headers.get('Content-Length', 0))
        if length == 0:
            self.send_error(400, 'Empty body')
            return
        body = self.rfile.read(length)
        try:
            event = json.loads(body)
        except json.JSONDecodeError:
            self.send_error(400, 'Invalid JSON')
            return
        if 'type' not in event:
            self.send_error(400, 'Missing "type" field')
            return
        if 'timestamp' not in event:
            event['timestamp'] = time.time()
        add_transcript_event(event)
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def _handle_transcript_clear(self):
        with _transcript_lock:
            _transcript.clear()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, format, *args):
        pass


class ThreadedHTTPServer(HTTPServer):
    """Handle each request in a new thread (needed for SSE + MJPEG)."""
    def process_request(self, request, client_address):
        t = threading.Thread(target=self.finish_request, args=(request, client_address), daemon=True)
        t.start()


def main():
    cam_thread = threading.Thread(target=_camera_loop, daemon=True)
    cam_thread.start()

    print(f'RoboCop Dashboard at http://0.0.0.0:{STREAM_PORT}')
    print(f'  Dashboard:   http://0.0.0.0:{STREAM_PORT}/')
    print(f'  Stream:      http://0.0.0.0:{STREAM_PORT}/stream')
    print(f'  Snapshot:    http://0.0.0.0:{STREAM_PORT}/snapshot')
    print(f'  Detections:  http://0.0.0.0:{STREAM_PORT}/api/detections')
    print(f'  Transcript:  http://0.0.0.0:{STREAM_PORT}/api/transcript')
    server = ThreadedHTTPServer(('0.0.0.0', STREAM_PORT), StreamHandler)
    server.serve_forever()


if __name__ == '__main__':
    main()
