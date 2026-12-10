"""KeevGO Global VPS Relay & Command-Mode Bootstrap Server."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import secrets
import time
from typing import Any, Dict, Optional
import zipfile

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from pydantic import BaseModel

from database.supabase_client import SupabaseGateway
from vps.tunnel_codec import decode_tunnel_frame

app = FastAPI(title="KeevGO Global VPS Relay", version="2.0.0")
_gw = SupabaseGateway()

# In-memory channel & join-token fallback when running offline/local
_LOCAL_TOKENS: Dict[str, Dict[str, Any]] = {}
_MASTERS: Dict[str, set[WebSocket]] = {}
_WORKERS: Dict[str, Dict[str, WebSocket]] = {}
_HTTP_WORKERS: Dict[str, Dict[str, float]] = {}
_HTTP_OUTBOX: Dict[str, Dict[str, list]] = {}
_HTTP_EVENTS: Dict[str, Dict[str, Any]] = {}
def _resolve_state_file() -> Path:
    custom = os.getenv("KEEVGO_RELAY_STATE_DIR", "").strip()
    if custom:
        d = Path(custom)
    elif Path("/opt/keevgo-relay").is_dir():
        d = Path("/opt/keevgo-relay/data")
    else:
        d = Path(__file__).resolve().parent.parent / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d / "relay_state.json"


_STATE_FILE = _resolve_state_file()
_PENDING_REQUESTS: Dict[str, Dict[str, Dict[str, Any]]] = {}
_APPROVED_NODES: Dict[str, Dict[str, Dict[str, Any]]] = {}
_SCANNER_DEVICES: Dict[str, Dict[str, Dict[str, Any]]] = {}
_LAST_SCAN_AT: Dict[str, float] = {}


def _load_relay_state() -> None:
    legacy = Path(__file__).resolve().parent / "relay_state.json"
    src = _STATE_FILE if _STATE_FILE.is_file() else legacy
    if src.is_file():
        try:
            data = json.loads(src.read_text(encoding="utf-8"))
            _PENDING_REQUESTS.update(data.get("pending") or {})
            _APPROVED_NODES.update(data.get("approved") or {})
            _SCANNER_DEVICES.update(data.get("scanner") or {})
        except Exception:
            pass
    if _gw.config.has_db_url:
        try:
            db_approved = _gw.load_approved_nodes()
            for ch, nodes in db_approved.items():
                _APPROVED_NODES.setdefault(ch, {}).update(nodes)
            db_scan = _gw.load_scanner_devices()
            for ch, nodes in db_scan.items():
                _SCANNER_DEVICES.setdefault(ch, {}).update(nodes)
        except Exception:
            pass


def _save_relay_state() -> None:
    try:
        tmp = _STATE_FILE.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(
                {"pending": _PENDING_REQUESTS, "approved": _APPROVED_NODES, "scanner": _SCANNER_DEVICES},
                indent=2,
            ),
            encoding="utf-8",
        )
        os.replace(tmp, _STATE_FILE)
    except Exception:
        pass


def build_scanner_snapshot(channel_id: str) -> Dict[str, Any]:
    """Build coalesced scanner fleet status across online, locked, pending, and offline nodes."""
    now = int(time.time())
    now_m = time.monotonic()
    workers = _WORKERS.get(channel_id, {})
    http_workers = {nid: ts for nid, ts in _HTTP_WORKERS.get(channel_id, {}).items() if (now_m - ts) < 35.0}
    pending = _PENDING_REQUESTS.get(channel_id, {})
    approved = _APPROVED_NODES.get(channel_id, {})
    known = _SCANNER_DEVICES.get(channel_id, {})

    all_ids = set(known.keys()) | set(workers.keys()) | set(http_workers.keys()) | set(pending.keys()) | set(approved.keys())
    devices = []
    counts = {"total": 0, "online": 0, "locked": 0, "pending": 0, "offline": 0}

    for nid in sorted(all_ids):
        rec = dict(known.get(nid) or approved.get(nid) or pending.get(nid) or {"node_id": nid, "name": nid, "os": "Windows"})
        is_connected = (nid in workers) or (nid in http_workers)
        is_pending = nid in pending
        is_approved = nid in approved
        screen_locked = bool(rec.get("screen_locked", False))
        last_seen = int(rec.get("last_seen") or rec.get("approved_at") or 0)

        if is_connected:
            if is_pending and not is_approved:
                stage = "pending"
                dot = "orange"
                counts["pending"] += 1
            elif screen_locked:
                stage = "locked"
                dot = "orange"
                counts["locked"] += 1
            else:
                stage = "online"
                dot = "green"
                counts["online"] += 1
        elif is_pending:
            stage = "pending"
            dot = "orange"
            counts["pending"] += 1
        elif last_seen > 0 and (now - last_seen) < 300:
            stage = "sleeping"
            dot = "orange"
            counts["locked"] += 1
        else:
            stage = "offline"
            dot = "red"
            counts["offline"] += 1

        counts["total"] += 1
        devices.append({
            "node_id": nid,
            "name": str(rec.get("name") or nid),
            "os": str(rec.get("os") or "Windows"),
            "mac_addr": str(rec.get("mac_addr") or ""),
            "stage": stage,
            "dot": dot,
            "connected": is_connected,
            "approved": is_approved,
            "screen_locked": screen_locked,
            "keep_awake": bool(rec.get("keep_awake", False)),
            "cpu_pct": float(rec.get("cpu_pct") or 0.0),
            "ram_pct": float(rec.get("ram_pct") or 0.0),
            "latency_ms": int(rec.get("latency_ms") or 0),
            "last_seen": last_seen,
        })

    return {"type": "scanner_state", "channel_id": channel_id, "counts": counts, "devices": devices, "ts": now}


_load_relay_state()


class JoinCodeCreateRequest(BaseModel):
    channel_id: str
    owner_user_id: Optional[str] = None
    relay_url: str = ""
    channel_secret: str = ""
    ttl_minutes: int = 30
    max_uses: int = 0  # <= 0 means unlimited devices


class DeviceRegisterRequest(BaseModel):
    device_id: str
    owner_user_id: Optional[str] = None
    hostname: str = ""
    os: str = ""
    arch: str = ""
    gpu_summary: str = ""
    device_token_hash: str = ""
    permanent_access: bool = False


@app.get("/health")
def health() -> Dict[str, Any]:
    now_m = time.monotonic()
    http_cnt = sum(1 for ch in _HTTP_WORKERS.values() for ts in ch.values() if (now_m - ts) < 35.0)
    return {
        "ok": True,
        "masters": sum(len(v) for v in _MASTERS.values()),
        "workers": sum(len(v) for v in _WORKERS.values()) + http_cnt,
        "db_connected": _gw.config.has_db_url,
    }


async def _send_to_worker(channel_id: str, node_id: str, raw: str) -> bool:
    workers = _WORKERS.get(channel_id, {})
    if node_id in workers:
        try:
            await workers[node_id].send_text(raw)
            return True
        except Exception:
            workers.pop(node_id, None)
    now_m = time.monotonic()
    if (now_m - _HTTP_WORKERS.get(channel_id, {}).get(node_id, 0.0)) < 35.0:
        box = _HTTP_OUTBOX.setdefault(channel_id, {}).setdefault(node_id, [])
        if len(box) < 200:
            box.append(raw)
        ev = _HTTP_EVENTS.get(channel_id, {}).get(node_id)
        if ev is not None:
            ev.set()
        return True
    return False


async def _broadcast_to_workers(channel_id: str, raw: str, exclude_id: str = "") -> int:
    sent = 0
    for nid in list(_WORKERS.get(channel_id, {}).keys()):
        if nid != exclude_id and await _send_to_worker(channel_id, nid, raw):
            sent += 1
    now_m = time.monotonic()
    for nid, ts in list(_HTTP_WORKERS.get(channel_id, {}).items()):
        if nid != exclude_id and (now_m - ts) < 35.0 and nid not in _WORKERS.get(channel_id, {}):
            if await _send_to_worker(channel_id, nid, raw):
                sent += 1
    return sent


_HTTP_SWEEPER_STARTED = False


def _ensure_http_sweeper() -> None:
    global _HTTP_SWEEPER_STARTED
    if _HTTP_SWEEPER_STARTED:
        return
    _HTTP_SWEEPER_STARTED = True
    import asyncio

    async def _sweep_loop() -> None:
        while True:
            await asyncio.sleep(15)
            now_m = time.monotonic()
            for ch_id, hmap in list(_HTTP_WORKERS.items()):
                expired = [nid for nid, ts in list(hmap.items()) if (now_m - ts) >= 35.0]
                for nid in expired:
                    hmap.pop(nid, None)
                    if nid not in _WORKERS.get(ch_id, {}):
                        notice = json.dumps({"type": "worker_offline", "node_id": nid})
                        for m_ws in list(_MASTERS.get(ch_id, set())):
                            try:
                                await m_ws.send_text(notice)
                            except Exception:
                                pass

    try:
        asyncio.create_task(_sweep_loop())
    except Exception:
        _HTTP_SWEEPER_STARTED = False


@app.post("/api/worker/sync/{channel_id}/{node_id}")
async def http_worker_sync(channel_id: str, node_id: str, request: Request, wait: float = 0.0) -> Dict[str, Any]:
    """HTTP fallback transport for networks/firewalls that block ws:// WebSockets."""
    _ensure_http_sweeper()
    ch_http = _HTTP_WORKERS.setdefault(channel_id, {})
    was_active = (time.monotonic() - ch_http.get(node_id, 0.0)) < 35.0
    ch_http[node_id] = time.monotonic()
    try:
        body = await request.json()
    except Exception:
        body = {}

    incoming = body.get("messages") or []
    outbox = _HTTP_OUTBOX.setdefault(channel_id, {}).setdefault(node_id, [])
    direct_replies: list[str] = []

    for msg in incoming:
        if not isinstance(msg, dict):
            continue
        mtype = msg.get("type")
        if mtype == "scanner_pong":
            now_ts = int(time.time())
            rec = _SCANNER_DEVICES.setdefault(channel_id, {}).setdefault(node_id, {"node_id": node_id})
            rec.update({
                "node_id": node_id,
                "name": str(msg.get("name") or rec.get("name") or node_id),
                "os": str(msg.get("os") or rec.get("os") or "Windows"),
                "mac_addr": str(msg.get("mac_addr") or rec.get("mac_addr") or ""),
                "screen_locked": bool(msg.get("screen_locked", False)),
                "keep_awake": bool(msg.get("keep_awake", False)),
                "cpu_pct": float(msg.get("cpu_pct") or 0.0),
                "ram_pct": float(msg.get("ram_pct") or 0.0),
                "latency_ms": int(msg.get("latency_ms") or 0),
                "stage": "locked" if msg.get("screen_locked") else "online",
                "last_seen": now_ts,
            })
            if _gw.config.has_db_url:
                try:
                    import asyncio
                    asyncio.create_task(asyncio.to_thread(_gw.upsert_scanner_device, channel_id, node_id, dict(rec)))
                except Exception:
                    pass
            continue

        if mtype in ("worker_join_request", "worker_hello"):
            now_ts = int(time.time())
            scan_rec = _SCANNER_DEVICES.setdefault(channel_id, {}).setdefault(node_id, {"node_id": node_id})
            scan_rec.update({
                "node_id": node_id,
                "name": str(msg.get("name") or node_id),
                "os": str(msg.get("os") or "Windows"),
                "mac_addr": str(msg.get("mac_addr") or scan_rec.get("mac_addr") or ""),
                "screen_locked": bool(msg.get("screen_locked", False)),
                "keep_awake": bool(msg.get("keep_awake", False)),
                "stage": "online",
                "last_seen": now_ts,
            })
            is_approved = node_id in _APPROVED_NODES.get(channel_id, {})
            if is_approved:
                _APPROVED_NODES[channel_id][node_id].update({
                    "name": msg.get("name", node_id),
                    "os": msg.get("os", "Windows"),
                    "capabilities": msg.get("capabilities") or {},
                })
                _save_relay_state()
                if mtype == "worker_join_request":
                    direct_replies.append(json.dumps({"type": "join_approved", "node_id": node_id}))
                fwd = json.dumps({
                    "type": "worker_hello",
                    "node_id": node_id,
                    "name": msg.get("name", node_id),
                    "os": msg.get("os", "Windows"),
                    "capabilities": msg.get("capabilities") or {},
                })
            else:
                req_obj = {
                    "type": "worker_join_request",
                    "node_id": node_id,
                    "request_id": str(msg.get("request_id") or f"req-{node_id}"),
                    "name": msg.get("name", node_id),
                    "os": msg.get("os", "Windows"),
                    "capabilities": msg.get("capabilities") or {},
                }
                _PENDING_REQUESTS.setdefault(channel_id, {})[node_id] = req_obj
                _save_relay_state()
                fwd = json.dumps(req_obj)
            for m_ws in list(_MASTERS.get(channel_id, set())):
                try:
                    await m_ws.send_text(fwd)
                except Exception:
                    pass
            continue

        if mtype == "task_response" and msg.get("stderr") == "Device pending Gateway approval.":
            if node_id in _APPROVED_NODES.get(channel_id, {}):
                direct_replies.append(json.dumps({"type": "join_approved", "node_id": node_id}))

        raw_fwd = json.dumps(msg)
        for m_ws in list(_MASTERS.get(channel_id, set())):
            try:
                await m_ws.send_text(raw_fwd)
            except Exception:
                pass

    if not was_active and not any(isinstance(m, dict) and m.get("type") in ("worker_join_request", "worker_hello") for m in incoming):
        meta = _APPROVED_NODES.get(channel_id, {}).get(node_id)
        if meta:
            hello_fwd = json.dumps({
                "type": "worker_hello",
                "node_id": node_id,
                "name": meta.get("name", node_id),
                "os": meta.get("os", "Windows"),
                "capabilities": meta.get("capabilities") or {},
            })
            for m_ws in list(_MASTERS.get(channel_id, set())):
                try:
                    await m_ws.send_text(hello_fwd)
                except Exception:
                    pass

    if wait > 0 and not incoming and not direct_replies and not outbox:
        import asyncio
        ev = _HTTP_EVENTS.setdefault(channel_id, {}).get(node_id)
        if ev is None:
            ev = asyncio.Event()
            _HTTP_EVENTS[channel_id][node_id] = ev
        ev.clear()
        if not outbox:
            try:
                await asyncio.wait_for(ev.wait(), timeout=min(20.0, max(0.5, float(wait))))
            except asyncio.TimeoutError:
                pass
        _HTTP_WORKERS.setdefault(channel_id, {})[node_id] = time.monotonic()

    drained = direct_replies + list(outbox)
    outbox.clear()
    return {"ok": True, "messages": drained}


@app.get("/api/scanner/fleet/{channel_id}")
def get_scanner_fleet(channel_id: str) -> Dict[str, Any]:
    return build_scanner_snapshot(channel_id)


@app.post("/api/scanner/broadcast/{channel_id}")
async def broadcast_scanner_ping(channel_id: str) -> Dict[str, Any]:
    now = time.monotonic()
    last = _LAST_SCAN_AT.get(channel_id, 0.0)
    pinged = 0
    if (now - last) >= 3.0:
        _LAST_SCAN_AT[channel_id] = now
        ping_pkt = json.dumps({"type": "task_request", "task_id": f"scan-{int(now)}", "action": "scanner.ping", "arguments": {"ts": int(time.time() * 1000)}})
        for nid, w_ws in list(_WORKERS.get(channel_id, {}).items()):
            try:
                await w_ws.send_text(ping_pkt)
                pinged += 1
            except Exception:
                _WORKERS.get(channel_id, {}).pop(nid, None)
    snap = build_scanner_snapshot(channel_id)
    snap["pinged"] = pinged
    return snap


_USER_CACHE: Dict[str, tuple[float, Dict[str, Any]]] = {}


@app.get("/api/resolve-user/{handle}")
def resolve_user_handle(handle: str, request: Request) -> Dict[str, Any]:
    """Resolve --username <handle> and auto-allocate global channel + server token."""
    clean = handle.strip().lower()
    if not clean:
        raise HTTPException(status_code=400, detail="Username is required")
    now_m = time.monotonic()
    cached = _USER_CACHE.get(clean)
    if cached and (now_m - cached[0]) < 300.0:
        user_info = cached[1]
    else:
        user_info = _gw.resolve_user_by_handle(clean) if _gw.config.has_db_url else None
        if user_info:
            _USER_CACHE[clean] = (now_m, user_info)
    if user_info and user_info.get("status") != "active":
        raise HTTPException(status_code=403, detail=f"Account status is {user_info.get('status')}")

    uid = (user_info or {}).get("user_id") or ""
    email = (user_info or {}).get("email") or clean
    slug = email.split("@")[0].lower() if "@" in email else clean
    channel_id = f"user-{slug}"
    relay_url = str(request.base_url).rstrip("/")
    return {
        "ok": True,
        "username": slug,
        "owner_user_id": uid,
        "channel_id": channel_id,
        "relay_url": relay_url,
        "server_token": secrets.token_urlsafe(24),
        "requires_gateway_approval": True,
    }


@app.post("/api/join-codes")
def create_join_code(req: JoinCodeCreateRequest, request: Request) -> Dict[str, Any]:
    code = f"KV-{secrets.token_hex(2).upper()}"
    relay_url = req.relay_url or str(request.base_url).rstrip("/")
    record = {
        "code": code,
        "owner_user_id": req.owner_user_id,
        "channel_id": req.channel_id,
        "relay_url": relay_url,
        "channel_secret": req.channel_secret or secrets.token_hex(16),
        "expires_at": time.time() + (req.ttl_minutes * 60),
        "max_uses": req.max_uses,
    }
    _LOCAL_TOKENS[code] = record
    if _gw.config.has_db_url:
        try:
            _gw.create_join_token(
                code=code,
                owner_user_id=req.owner_user_id,
                channel_id=req.channel_id,
                relay_url=relay_url,
                channel_secret=record["channel_secret"],
                ttl_minutes=req.ttl_minutes,
                max_uses=req.max_uses,
            )
        except Exception:
            pass
    return {
        "code": code,
        "channel_id": req.channel_id,
        "relay_url": relay_url,
        "linux_cmd": f"curl -sL {relay_url}/join/{code} | python3 -",
        "windows_cmd": f"irm {relay_url}/ps/{code} | iex",
        "cli_cmd": f"python -m vps.node_runner join {code} --relay {relay_url}",
    }


@app.get("/api/join-codes/{code}")
def resolve_join_code(code: str) -> Dict[str, Any]:
    upper = code.strip().upper()
    if upper in _LOCAL_TOKENS:
        rec = _LOCAL_TOKENS[upper]
        if time.time() <= float(rec["expires_at"]):
            return rec
    if _gw.config.has_db_url:
        row = _gw.resolve_join_token(upper)
        if row:
            return row
    raise HTTPException(status_code=404, detail="Invalid or expired KeevGO Join Code")


@app.post("/api/devices/register")
def register_device(req: DeviceRegisterRequest, background_tasks: BackgroundTasks) -> Dict[str, Any]:
    if _gw.config.has_db_url:
        def _bg():
            try:
                _gw.register_global_device(
                    device_id=req.device_id,
                    owner_user_id=req.owner_user_id,
                    hostname=req.hostname,
                    os_name=req.os,
                    arch=req.arch,
                    gpu_summary=req.gpu_summary,
                    device_token_hash=req.device_token_hash,
                    permanent_access=req.permanent_access,
                )
            except Exception:
                pass
        background_tasks.add_task(_bg)
    return {"ok": True, "device_id": req.device_id}


@app.get("/connect/{username}", response_class=PlainTextResponse)
def linux_connect_bootstrap(username: str, request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    repo_url = "https://github.com/Shakti019/KeevGO-Distributed-Compute-System.git"
    return f'''#!/usr/bin/env python3
import os, subprocess, sys
from pathlib import Path

print("\\033[96m\\033[1m  KeevGO Global Auto-Setup & Connect (@{username})\\033[0m")
root = Path.cwd()
if not (root / "vps" / "node_runner.py").is_file():
    if (root / "KeevGO-Distributed-Compute-System" / "vps").is_dir():
        root = root / "KeevGO-Distributed-Compute-System"
    else:
        target = Path.home() / ".keevgo" / "runtime"
        target.parent.mkdir(parents=True, exist_ok=True)
        if not (target / ".git").is_dir():
            subprocess.check_call(["git", "clone", "--depth", "1", "{repo_url}", str(target)])
        else:
            subprocess.call(["git", "-C", str(target), "pull", "--ff-only"])
        root = target

os.chdir(str(root))
subprocess.call([sys.executable, "-m", "pip", "install", "-q", "websockets", "psutil"])
sys.exit(subprocess.call([sys.executable, "-m", "vps.node_runner", "connect", "--username", "{username}", "--relay", "{base}"]))
'''


_PY_BUNDLE_CACHE: bytes | None = None


def _get_py_bundle_zip() -> bytes:
    global _PY_BUNDLE_CACHE
    if _PY_BUNDLE_CACHE is not None:
        return _PY_BUNDLE_CACHE
    root = Path(__file__).resolve().parent.parent
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for pkg in ("vps", "worker", "bootstrap"):
            pkg_dir = root / pkg
            if not pkg_dir.is_dir():
                continue
            for py_file in pkg_dir.rglob("*.py"):
                if "__pycache__" in py_file.parts:
                    continue
                zf.write(py_file, arcname=str(py_file.relative_to(root)))
    _PY_BUNDLE_CACHE = buf.getvalue()
    return _PY_BUNDLE_CACHE


@app.get("/")
def serve_landing_site() -> Response:
    root = Path(__file__).resolve().parent.parent
    site_file = root / "site" / "index.html"
    if site_file.is_file():
        return HTMLResponse(site_file.read_text(encoding="utf-8"))
    return HTMLResponse("<h3>KeevGO Global Relay Running</h3>")


@app.get("/dl/KeevGO-Setup.exe")
def download_desktop_installer() -> Response:
    root = Path(__file__).resolve().parent.parent
    exe_file = root / "dl" / "KeevGO-Setup.exe"
    if not exe_file.is_file():
        raise HTTPException(status_code=404, detail="KeevGO-Setup.exe not uploaded yet")
    return FileResponse(
        path=str(exe_file),
        media_type="application/octet-stream",
        filename="KeevGO-Setup.exe",
    )


@app.get("/dl/desktop_version.json")
def desktop_version_manifest() -> Dict[str, Any]:
    root = Path(__file__).resolve().parent.parent
    manifest_file = root / "dl" / "desktop_version.json"
    if manifest_file.is_file():
        try:
            return json.loads(manifest_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "version": "2.1.0",
        "sha256": "",
        "url": "/dl/KeevGO-Setup.exe",
        "notes": "KeevGO Desktop latest build",
    }


@app.get("/dl/keevgo_bundle.zip")
def download_python_bundle() -> Response:
    data = _get_py_bundle_zip()
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="keevgo_bundle.zip"'},
    )


@app.get("/ps-connect/{username}", response_class=PlainTextResponse)
def windows_connect_bootstrap(username: str, request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    return (
        f'$ErrorActionPreference = "SilentlyContinue"\n'
        f'function _dl($u, $p) {{\n'
        f'  try {{ (New-Object System.Net.WebClient).DownloadFile($u, $p); return }} catch {{}}\n'
        f'  Invoke-WebRequest -UseBasicParsing -Uri $u -OutFile $p -TimeoutSec 30\n'
        f'}}\n'
        f'Write-Host "`n  KeevGO Universal Auto-Heal & Connect (@{username})`n" -ForegroundColor Cyan\n'
        f'Stop-Process -Name keevgo -Force -ErrorAction SilentlyContinue\n'
        f'Start-Sleep -Milliseconds 400\n'
        f'$dir = Join-Path $env:LOCALAPPDATA "KeevGO"\n'
        f'New-Item -ItemType Directory -Force -Path $dir | Out-Null\n'
        f'$exe = Join-Path $dir "keevgo.exe"\n'
        f'$is64 = [Environment]::Is64BitOperatingSystem -and ($env:PROCESSOR_ARCHITECTURE -eq "AMD64" -or $env:PROCESSOR_ARCHITEW6432 -eq "AMD64")\n'
        f'$exeOk = $false\n'
        f'if ($is64) {{\n'
        f'  for ($i = 1; $i -le 3; $i++) {{\n'
        f'    try {{\n'
        f'      _dl "{base}/dl/keevgo.exe" $exe\n'
        f'      if (Test-Path $exe) {{\n'
        f'        $bytes = [System.IO.File]::ReadAllBytes($exe)\n'
        f'        if ($bytes.Length -gt 5000000 -and $bytes[0] -eq 0x4D -and $bytes[1] -eq 0x5A) {{\n'
        f'          & $exe --help *> $null\n'
        f'          if ($LASTEXITCODE -eq 0) {{ $exeOk = $true; break }}\n'
        f'        }}\n'
        f'      }}\n'
        f'    }} catch {{}}\n'
        f'    Start-Sleep -Seconds (2 * $i)\n'
        f'  }}\n'
        f'}}\n'
        f'if ($exeOk) {{\n'
        f'  Write-Host "[OK] Verified keevgo.exe; launching with automatic WS/HTTP fallback..." -ForegroundColor Green\n'
        f'  & $exe connect --username "{username}" --relay "{base}"\n'
        f'  exit $LASTEXITCODE\n'
        f'}}\n'
        f'Write-Host "[FALLBACK] Executable blocked or incompatible; switching to Universal Python Bundle..." -ForegroundColor Yellow\n'
        f'$pyCmd = $null\n'
        f'foreach ($c in @("python", "python3", "py")) {{\n'
        f'  $found = Get-Command $c -ErrorAction SilentlyContinue\n'
        f'  if ($found) {{ $pyCmd = $c; break }}\n'
        f'}}\n'
        f'if (-not $pyCmd -and (Get-Command winget -ErrorAction SilentlyContinue)) {{\n'
        f'  Write-Host "[SETUP] Installing Python 3.11 via winget..." -ForegroundColor Cyan\n'
        f'  winget install -e --id Python.Python.3.11 --silent --accept-package-agreements --accept-source-agreements | Out-Null\n'
        f'  $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")\n'
        f'  foreach ($c in @("python", "python3", "py")) {{\n'
        f'    if (Get-Command $c -ErrorAction SilentlyContinue) {{ $pyCmd = $c; break }}\n'
        f'  }}\n'
        f'}}\n'
        f'if (-not $pyCmd) {{\n'
        f'  Write-Host "[ERROR] Neither keevgo.exe nor Python 3 could run on this PC." -ForegroundColor Red\n'
        f'  Write-Host "Install Python 3 from https://www.python.org/downloads/ and re-run this command." -ForegroundColor Yellow\n'
        f'  exit 1\n'
        f'}}\n'
        f'$bundleZip = Join-Path $dir "keevgo_bundle.zip"\n'
        f'$bundleDir = Join-Path $dir "py_bundle"\n'
        f'_dl "{base}/dl/keevgo_bundle.zip" $bundleZip\n'
        f'if (Test-Path $bundleDir) {{ Remove-Item -Recurse -Force $bundleDir }}\n'
        f'Expand-Archive -Path $bundleZip -DestinationPath $bundleDir -Force\n'
        f'Set-Location $bundleDir\n'
        f'$env:PYTHONPATH = $bundleDir\n'
        f'if ($pyCmd -eq "py") {{\n'
        f'  & py -3 -m pip install -q websockets psutil 2>$null\n'
        f'  & py -3 -m vps.node_runner connect --username "{username}" --relay "{base}"\n'
        f'}} else {{\n'
        f'  & $pyCmd -m pip install -q websockets psutil 2>$null\n'
        f'  & $pyCmd -m vps.node_runner connect --username "{username}" --relay "{base}"\n'
        f'}}\n'
    )


@app.get("/cmd-connect/{username}", response_class=PlainTextResponse)
def windows_cmd_connect_bootstrap(username: str, request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    return (
        "@echo off\r\n"
        "taskkill /F /IM keevgo.exe >nul 2>&1\r\n"
        f'powershell -NoProfile -ExecutionPolicy Bypass -Command "(New-Object Net.WebClient).DownloadString(\'{base}/ps-connect/{username}\') | iex"\r\n'
    )


@app.get("/join/{code}", response_class=PlainTextResponse)
def linux_bootstrap_script(code: str, request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    return f'''#!/usr/bin/env python3
import os, sys, subprocess
print("\\033[96m\\033[1m")
print(r"""
  _  __               ____  ___
 | |/ /___  ___ __ __/ ___|/ _ \\
 | ' // _ \\/ -_) V / |  _| | | |
 |_|\\_\\___/\\___|\\_/ \\____|\\___/
""")
print("\\033[0m  =[ KeevGO Global VPS Bootstrapper | Code: {code} ]=\\n")
if os.path.isdir("KeevGO-Distributed-Compute-System"):
    os.chdir("KeevGO-Distributed-Compute-System")
if os.path.isdir("vps"):
    sys.exit(subprocess.call([sys.executable, "-m", "vps.node_runner", "join", "{code}", "--relay", "{base}"]))
print("Run inside KeevGO repo or install keevgo-node CLI: pip install websockets psutil")
'''


@app.get("/ps/{code}", response_class=PlainTextResponse)
def windows_bootstrap_script(code: str, request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    return (
        f'Write-Host "`n  KeevGO Global Command Mode ({code})`n" -ForegroundColor Cyan\n'
        f'$dir = Join-Path $env:LOCALAPPDATA "KeevGO"\n'
        f'New-Item -ItemType Directory -Force -Path $dir | Out-Null\n'
        f'$exe = Join-Path $dir "keevgo.exe"\n'
        f'Invoke-WebRequest -UseBasicParsing -Uri "{base}/dl/keevgo.exe" -OutFile $exe\n'
        f'& $exe join "{code}" --relay "{base}"\n'
    )


@app.websocket("/ws/master/{channel_id}")
async def ws_master(websocket: WebSocket, channel_id: str) -> None:
    await websocket.accept()
    _ensure_http_sweeper()
    _MASTERS.setdefault(channel_id, set()).add(websocket)

    # Replay cached pending requests & online approved workers (both WS and active HTTP fallback)
    for req_item in list(_PENDING_REQUESTS.get(channel_id, {}).values()):
        try:
            await websocket.send_text(json.dumps(req_item))
        except Exception:
            pass
    now_m = time.monotonic()
    online_nids = list(_WORKERS.get(channel_id, {}).keys()) + [
        nid for nid, ts in list(_HTTP_WORKERS.get(channel_id, {}).items())
        if (now_m - ts) < 35.0 and nid not in _WORKERS.get(channel_id, {})
    ]
    for nid in online_nids:
        meta = _APPROVED_NODES.get(channel_id, {}).get(nid)
        if meta:
            try:
                await websocket.send_text(json.dumps({
                    "type": "worker_hello",
                    "node_id": nid,
                    "name": meta.get("name", nid),
                    "os": meta.get("os", "linux"),
                    "capabilities": meta.get("capabilities") or {},
                }))
            except Exception:
                pass

    try:
        while True:
            raw = await websocket.receive_text()
            if raw.startswith(('{"type":"tunnel_z"', '{"type":"tunnel_batch"')):
                routed = False
                try:
                    inner_msgs = decode_tunnel_frame(raw)
                    for im in inner_msgs:
                        im_type = im.get("type")
                        im_tid = str(im.get("node_id") or "")
                        if im_type == "join_approved" and im_tid:
                            pending_item = _PENDING_REQUESTS.get(channel_id, {}).pop(im_tid, None) or {}
                            approved_meta = {
                                "node_id": im_tid,
                                "name": pending_item.get("name", im_tid),
                                "os": pending_item.get("os", "linux"),
                                "capabilities": pending_item.get("capabilities") or {},
                                "approved_at": int(time.time()),
                            }
                            _APPROVED_NODES.setdefault(channel_id, {})[im_tid] = approved_meta
                            _save_relay_state()
                        elif im_type == "join_rejected" and im_tid:
                            _PENDING_REQUESTS.get(channel_id, {}).pop(im_tid, None)
                            _APPROVED_NODES.get(channel_id, {}).pop(im_tid, None)
                            _save_relay_state()
                    target_ids = {str(m.get("node_id") or "") for m in inner_msgs if m.get("node_id")}
                    if len(target_ids) == 1:
                        tid = next(iter(target_ids))
                        await _send_to_worker(channel_id, tid, raw)
                        routed = True
                except Exception:
                    pass
                if not routed:
                    await _broadcast_to_workers(channel_id, raw)
                continue
            msg = json.loads(raw)
            mtype = msg.get("type")
            target_id = str(msg.get("node_id") or "")
            workers = _WORKERS.get(channel_id, {})

            if mtype == "scanner_scan":
                now_m = time.monotonic()
                if (now_m - _LAST_SCAN_AT.get(channel_id, 0.0)) >= 3.0:
                    _LAST_SCAN_AT[channel_id] = now_m
                    ping_pkt = json.dumps({"type": "task_request", "task_id": f"scan-{int(now_m)}", "action": "scanner.ping", "arguments": {"ts": int(time.time() * 1000)}})
                    await _broadcast_to_workers(channel_id, ping_pkt)
                await websocket.send_text(json.dumps(build_scanner_snapshot(channel_id)))
                continue

            if mtype == "scanner_wake" and target_id:
                rec = _SCANNER_DEVICES.setdefault(channel_id, {}).setdefault(target_id, {"node_id": target_id})
                rec["pending_wake"] = True
                mac = str(msg.get("mac_addr") or rec.get("mac_addr") or "")
                if mac:
                    wol_pkt = json.dumps({"type": "task_request", "task_id": f"wol-{int(time.time())}", "action": "scanner.wol", "arguments": {"mac_addr": mac, "target_node_id": target_id}})
                    await _broadcast_to_workers(channel_id, wol_pkt, exclude_id=target_id)
                await _send_to_worker(
                    channel_id,
                    target_id,
                    json.dumps({"type": "task_request", "task_id": f"ping-{int(time.time())}", "action": "scanner.ping", "arguments": {"ts": int(time.time() * 1000)}}),
                )
                await websocket.send_text(json.dumps(build_scanner_snapshot(channel_id)))
                continue

            if mtype == "join_approved" and target_id:
                pending_item = _PENDING_REQUESTS.get(channel_id, {}).pop(target_id, None) or {}
                approved_meta = {
                    "node_id": target_id,
                    "name": pending_item.get("name", target_id),
                    "os": pending_item.get("os", "linux"),
                    "capabilities": pending_item.get("capabilities") or {},
                    "approved_at": int(time.time()),
                }
                _APPROVED_NODES.setdefault(channel_id, {})[target_id] = approved_meta
                _save_relay_state()
                if _gw.config.has_db_url:
                    try:
                        import asyncio
                        asyncio.create_task(asyncio.to_thread(_gw.save_approved_node, channel_id, target_id, approved_meta))
                    except Exception:
                        pass
                await _send_to_worker(channel_id, target_id, raw)
                continue

            if mtype == "join_rejected" and target_id:
                _PENDING_REQUESTS.get(channel_id, {}).pop(target_id, None)
                _APPROVED_NODES.get(channel_id, {}).pop(target_id, None)
                _save_relay_state()
                if _gw.config.has_db_url:
                    try:
                        import asyncio
                        asyncio.create_task(asyncio.to_thread(_gw.remove_approved_node, channel_id, target_id))
                    except Exception:
                        pass
                await _send_to_worker(channel_id, target_id, raw)
                if target_id in workers:
                    try:
                        await workers[target_id].close()
                    except Exception:
                        pass
                continue

            if target_id:
                await _send_to_worker(channel_id, target_id, raw)
            else:
                await _broadcast_to_workers(channel_id, raw)
    except WebSocketDisconnect:
        pass
    finally:
        _MASTERS.get(channel_id, set()).discard(websocket)


@app.websocket("/ws/worker/{channel_id}")
async def ws_worker(websocket: WebSocket, channel_id: str, node_id: str = "") -> None:
    await websocket.accept()
    nid = node_id or f"vps-{secrets.token_hex(4)}"
    _WORKERS.setdefault(channel_id, {})[nid] = websocket
    try:
        while True:
            raw = await websocket.receive_text()
            if raw.startswith(('{"type":"tunnel_z"', '{"type":"tunnel_batch"')):
                for m_ws in list(_MASTERS.get(channel_id, set())):
                    try:
                        await m_ws.send_text(raw)
                    except Exception:
                        pass
                continue
            msg = json.loads(raw)
            mtype = msg.get("type")

            if mtype == "scanner_pong":
                now_ts = int(time.time())
                rec = _SCANNER_DEVICES.setdefault(channel_id, {}).setdefault(nid, {"node_id": nid})
                rec.update({
                    "node_id": nid,
                    "name": str(msg.get("name") or rec.get("name") or nid),
                    "os": str(msg.get("os") or rec.get("os") or "Windows"),
                    "mac_addr": str(msg.get("mac_addr") or rec.get("mac_addr") or ""),
                    "screen_locked": bool(msg.get("screen_locked", False)),
                    "keep_awake": bool(msg.get("keep_awake", False)),
                    "cpu_pct": float(msg.get("cpu_pct") or 0.0),
                    "ram_pct": float(msg.get("ram_pct") or 0.0),
                    "latency_ms": int(msg.get("latency_ms") or 0),
                    "stage": "locked" if msg.get("screen_locked") else "online",
                    "last_seen": now_ts,
                })
                if _gw.config.has_db_url:
                    try:
                        import asyncio
                        asyncio.create_task(asyncio.to_thread(_gw.upsert_scanner_device, channel_id, nid, dict(rec)))
                    except Exception:
                        pass
                continue

            if mtype in ("worker_join_request", "worker_hello"):
                now_ts = int(time.time())
                scan_rec = _SCANNER_DEVICES.setdefault(channel_id, {}).setdefault(nid, {"node_id": nid})
                scan_rec.update({
                    "node_id": nid,
                    "name": str(msg.get("name") or nid),
                    "os": str(msg.get("os") or "linux"),
                    "mac_addr": str(msg.get("mac_addr") or scan_rec.get("mac_addr") or ""),
                    "screen_locked": bool(msg.get("screen_locked", False)),
                    "keep_awake": bool(msg.get("keep_awake", False)),
                    "stage": "online",
                    "last_seen": now_ts,
                })
                is_approved = nid in _APPROVED_NODES.get(channel_id, {})
                if is_approved:
                    # Persistent approval cache: auto-approve & announce online immediately
                    _APPROVED_NODES[channel_id][nid].update({
                        "name": msg.get("name", nid),
                        "os": msg.get("os", "linux"),
                        "capabilities": msg.get("capabilities") or {},
                    })
                    _save_relay_state()
                    await websocket.send_text(json.dumps({"type": "join_approved", "node_id": nid}))
                    fwd = json.dumps({
                        "type": "worker_hello",
                        "node_id": nid,
                        "name": msg.get("name", nid),
                        "os": msg.get("os", "linux"),
                        "capabilities": msg.get("capabilities") or {},
                    })
                else:
                    # Cache in pending queue so Master can approve immediately OR later
                    req_obj = {
                        "type": "worker_join_request",
                        "node_id": nid,
                        "request_id": str(msg.get("request_id") or f"req-{nid}"),
                        "name": msg.get("name", nid),
                        "os": msg.get("os", "linux"),
                        "capabilities": msg.get("capabilities") or {},
                    }
                    _PENDING_REQUESTS.setdefault(channel_id, {})[nid] = req_obj
                    _save_relay_state()
                    fwd = json.dumps(req_obj)

                for m_ws in list(_MASTERS.get(channel_id, set())):
                    try:
                        await m_ws.send_text(fwd)
                    except Exception:
                        pass
                continue

            if mtype == "task_response" and msg.get("stderr") == "Device pending Gateway approval.":
                if nid in _APPROVED_NODES.get(channel_id, {}):
                    try:
                        await websocket.send_text(json.dumps({"type": "join_approved", "node_id": nid}))
                    except Exception:
                        pass

            for m_ws in list(_MASTERS.get(channel_id, set())):
                try:
                    await m_ws.send_text(raw)
                except Exception:
                    pass
    except WebSocketDisconnect:
        pass
    finally:
        _WORKERS.get(channel_id, {}).pop(nid, None)
        notice = json.dumps({"type": "worker_offline", "node_id": nid})
        for m_ws in list(_MASTERS.get(channel_id, set())):
            try:
                await m_ws.send_text(notice)
            except Exception:
                pass
