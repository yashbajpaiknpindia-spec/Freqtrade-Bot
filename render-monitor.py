#!/usr/bin/env python3
"""Run Freqtrade behind a small reverse proxy and expose /memory."""
from __future__ import annotations
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from select import select
from urllib.parse import urlsplit

UPSTREAM_HOST = "127.0.0.1"
UPSTREAM_PORT = int(os.environ.get("FREQTRADE_INTERNAL_PORT", "10001"))
LISTEN_HOST = "0.0.0.0"
LISTEN_PORT = int(os.environ.get("PORT", "10000"))
DATA_DIR = Path("/var/data")
PEAK_FILE = DATA_DIR / "freqtrade-memory-peak.json"
SAMPLE_SECONDS = 5

state_lock = threading.Lock()
state = {
    "current_rss_mb": 0.0,
    "peak_rss_mb": 0.0,
    "peak_recorded_at": None,
    "sampled_at": None,
    "uptime_seconds": 0,
    "process_count": 0,
}
start_time = time.time()
child: subprocess.Popen | None = None


def read_peak():
    try:
        saved = json.loads(PEAK_FILE.read_text())
        state["peak_rss_mb"] = float(saved.get("peak_rss_mb", 0.0))
        state["peak_recorded_at"] = saved.get("peak_recorded_at")
    except (OSError, ValueError, TypeError):
        pass


def process_tree_rss(root_pid: int):
    ppid_map = {}
    rss_map = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            stat = (entry / "stat").read_text()
            tail = stat[stat.rfind(")") + 2:].split()
            ppid = int(tail[1])
            status = (entry / "status").read_text()
            rss_kb = 0
            for line in status.splitlines():
                if line.startswith("VmRSS:"):
                    rss_kb = int(line.split()[1])
                    break
            ppid_map[pid] = ppid
            rss_map[pid] = rss_kb
        except (OSError, ValueError, IndexError):
            continue
    descendants = {root_pid}
    changed = True
    while changed:
        changed = False
        for pid, ppid in ppid_map.items():
            if ppid in descendants and pid not in descendants:
                descendants.add(pid)
                changed = True
    total_kb = sum(rss_map.get(pid, 0) for pid in descendants)
    return total_kb / 1024.0, sum(1 for pid in descendants if pid in rss_map)


def memory_sampler():
    read_peak()
    while True:
        try:
            rss, count = process_tree_rss(os.getpid())
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            changed_peak = False
            with state_lock:
                state["current_rss_mb"] = round(rss, 1)
                state["process_count"] = count
                state["sampled_at"] = now
                state["uptime_seconds"] = int(time.time() - start_time)
                if rss > state["peak_rss_mb"]:
                    state["peak_rss_mb"] = round(rss, 1)
                    state["peak_recorded_at"] = now
                    changed_peak = True
                snapshot = dict(state)
            if changed_peak or not PEAK_FILE.exists():
                try:
                    DATA_DIR.mkdir(parents=True, exist_ok=True)
                    tmp = PEAK_FILE.with_suffix(".tmp")
                    tmp.write_text(json.dumps({
                        "peak_rss_mb": snapshot["peak_rss_mb"],
                        "peak_recorded_at": snapshot["peak_recorded_at"],
                    }))
                    tmp.replace(PEAK_FILE)
                except OSError as exc:
                    print(f"[memory-monitor] Could not persist peak: {exc}", flush=True)
        except Exception as exc:
            print(f"[memory-monitor] Sampling error: {exc}", flush=True)
        time.sleep(SAMPLE_SECONDS)


MEMORY_HTML = '''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Bot Memory</title><style>
:root{color-scheme:dark}body{font:16px system-ui;background:#0b0d12;color:#eef1f6;margin:0;padding:28px}.wrap{max-width:760px;margin:auto}h1{font-size:25px}.sub{color:#9ba5b5}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;margin-top:24px}.card{background:#171b24;border:1px solid #303747;border-radius:14px;padding:20px}.label{color:#aab4c4;font-size:13px}.value{font-size:34px;font-weight:700;margin-top:8px}.unit{font-size:15px;color:#aab4c4}.bar{height:10px;background:#303747;border-radius:20px;margin-top:15px;overflow:hidden}.fill{height:100%;width:0;background:#d5b46a}.foot{margin-top:22px;color:#9ba5b5;font-size:13px}a{color:#e0c27b}</style></head><body><div class="wrap"><h1>Bot memory usage</h1><div class="sub">Live process-tree RAM monitor · refreshes every 5 seconds</div><div class="grid"><div class="card"><div class="label">CURRENT MEMORY</div><div class="value" id="current">— <span class="unit">MB</span></div></div><div class="card"><div class="label">PEAK MEMORY RECORDED</div><div class="value" id="peak">— <span class="unit">MB</span></div><div class="bar"><div class="fill" id="bar"></div></div></div></div><div class="foot">Peak is retained on the Render persistent disk across restarts. It measures this service's process tree, not the whole host. <span id="meta"></span><br><a href="/">Return to FreqUI</a></div></div><script>
async function refresh(){try{const r=await fetch('/memory.json',{cache:'no-store'});if(!r.ok)throw new Error('HTTP '+r.status);const d=await r.json();document.getElementById('current').innerHTML=d.current_rss_mb+' <span class="unit">MB</span>';document.getElementById('peak').innerHTML=d.peak_rss_mb+' <span class="unit">MB</span>';const p=d.peak_rss_mb?Math.min(100,d.current_rss_mb/d.peak_rss_mb*100):0;document.getElementById('bar').style.width=p+'%';document.getElementById('meta').textContent=' Last sample: '+(d.sampled_at||'—')+' · uptime: '+Math.floor(d.uptime_seconds/60)+' min · processes: '+d.process_count+' · peak timestamp: '+(d.peak_recorded_at||'—');}catch(e){document.getElementById('meta').textContent=' Monitor not ready: '+e.message;}}refresh();setInterval(refresh,5000);
</script></body></html>'''.encode('utf-8')


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, fmt, *args):
        if self.path.startswith("/memory"):
            return
        super().log_message(fmt, *args)

    def do_GET(self): self.forward()
    def do_POST(self): self.forward()
    def do_PUT(self): self.forward()
    def do_PATCH(self): self.forward()
    def do_DELETE(self): self.forward()
    def do_OPTIONS(self): self.forward()
    def do_HEAD(self): self.forward()

    def forward(self):
        path = urlsplit(self.path).path
        if path == "/memory" or path == "/memory/":
            body = MEMORY_HTML
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD": self.wfile.write(body)
            return
        if path == "/memory.json":
            with state_lock: payload = json.dumps(state).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.headers.get("Upgrade", "").lower() == "websocket":
            return self.websocket_tunnel()
        body = None
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length:
            body = self.rfile.read(length)
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in {"host", "connection", "content-length", "transfer-encoding"}}
        conn = http.client.HTTPConnection(UPSTREAM_HOST, UPSTREAM_PORT, timeout=90)
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            response = conn.getresponse()
            payload = response.read()
            self.send_response(response.status, response.reason)
            for key, value in response.getheaders():
                if key.lower() not in {"connection", "transfer-encoding", "content-length", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "upgrade"}:
                    self.send_header(key, value)
            if response.status not in (204, 304) and self.command != "HEAD":
                self.send_header("Content-Length", str(len(payload)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD" and response.status not in (204, 304):
                self.wfile.write(payload)
        except Exception as exc:
            try:
                payload = json.dumps({"detail": f"Freqtrade API proxy error: {exc}"}).encode()
                self.send_response(502)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except Exception:
                pass
        finally:
            conn.close()

    def websocket_tunnel(self):
        upstream = None
        try:
            upstream = socket.create_connection((UPSTREAM_HOST, UPSTREAM_PORT), timeout=15)
            request = f"{self.command} {self.path} {self.request_version}\r\n"
            upstream.sendall(request.encode("latin-1"))
            for key, value in self.headers.items():
                if key.lower() == "host": value = f"{UPSTREAM_HOST}:{UPSTREAM_PORT}"
                upstream.sendall(f"{key}: {value}\r\n".encode("latin-1"))
            upstream.sendall(b"\r\n")
            self.connection.setblocking(False)
            upstream.setblocking(False)
            sockets = [self.connection, upstream]
            while True:
                readable, _, exceptional = select(sockets, [], sockets, 60)
                if exceptional or not readable:
                    if exceptional: break
                    continue
                for source in readable:
                    data = source.recv(65536)
                    if not data: return
                    target = upstream if source is self.connection else self.connection
                    target.sendall(data)
        except Exception as exc:
            print(f"[proxy] WebSocket tunnel ended: {exc}", flush=True)
        finally:
            if upstream:
                try: upstream.close()
                except OSError: pass


def shutdown(*_):
    global child
    if child and child.poll() is None:
        child.terminate()
        try: child.wait(timeout=20)
        except subprocess.TimeoutExpired:
            child.kill()
    raise SystemExit(0)


def main():
    global child
    if "--" not in sys.argv:
        raise SystemExit("Usage: render-monitor.py -- <freqtrade command>")
    command = sys.argv[sys.argv.index("--") + 1:]
    if not command:
        raise SystemExit("Missing Freqtrade command")
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    threading.Thread(target=memory_sampler, daemon=True, name="memory-sampler").start()
    child = subprocess.Popen(command)
    print(f"[freqtrade-render] Freqtrade PID {child.pid}; API upstream {UPSTREAM_HOST}:{UPSTREAM_PORT}; public port {LISTEN_PORT}", flush=True)
    server = ThreadingHTTPServer((LISTEN_HOST, LISTEN_PORT), ProxyHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="api-proxy")
    thread.start()
    try:
        exit_code = child.wait()
    finally:
        server.shutdown()
        server.server_close()
    raise SystemExit(exit_code)

if __name__ == "__main__":
    main()
