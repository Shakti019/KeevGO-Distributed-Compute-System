"""KeevGO Global VPS Relay & Command-Mode Bootstrap Server."""

from __future__ import annotations

import json
import os
import secrets
import time
from typing import Any, Dict, Optional

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from database.supabase_client import SupabaseGateway

app = FastAPI(title="KeevGO Global VPS Relay", version="2.0.0")
_gw = SupabaseGateway()

# In-memory channel & join-token fallback when running offline/local
_LOCAL_TOKENS: Dict[str, Dict[str, Any]] = {}
_MASTERS: Dict[str, set[WebSocket]] = {}
_WORKERS: Dict[str, Dict[str, WebSocket]] = {}


class JoinCodeCreateRequest(BaseModel):
    channel_id: str
    owner_user_id: Optional[str] = None
    relay_url: str = ""
    channel_secret: str = ""
    ttl_minutes: int = 30
    max_uses: int = 10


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
    return {
        "ok": True,
        "masters": sum(len(v) for v in _MASTERS.values()),
        "workers": sum(len(v) for v in _WORKERS.values()),
        "db_connected": _gw.config.has_db_url,
    }


@app.get("/api/resolve-user/{handle}")
def resolve_user_handle(handle: str, request: Request) -> Dict[str, Any]:
    """Resolve --username <handle> and auto-allocate global channel + server token."""
    clean = handle.strip().lower()
    if not clean:
        raise HTTPException(status_code=400, detail="Username is required")
    user_info = _gw.resolve_user_by_handle(clean) if _gw.config.has_db_url else None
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


@app.get("/ps-connect/{username}", response_class=PlainTextResponse)
def windows_connect_bootstrap(username: str, request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    repo_url = "https://github.com/Shakti019/KeevGO-Distributed-Compute-System.git"
    return (
        f'Write-Host "`n  KeevGO Global Auto-Setup & Connect (@{username})`n" -ForegroundColor Cyan\n'
        f'$root = Get-Location\n'
        f'if (Test-Path ".\\KeevGO-Distributed-Compute-System\\vps") {{ Set-Location ".\\KeevGO-Distributed-Compute-System" }}\n'
        f'elseif (-not (Test-Path ".\\vps\\node_runner.py")) {{\n'
        f'  $rt = Join-Path $env:USERPROFILE ".keevgo\\runtime"\n'
        f'  if (-not (Test-Path (Join-Path $rt ".git"))) {{ git clone --depth 1 "{repo_url}" $rt }}\n'
        f'  else {{ git -C $rt pull --ff-only }}\n'
        f'  Set-Location $rt\n'
        f'}}\n'
        f'$py = if (Test-Path ".\\.venv\\Scripts\\python.exe") {{ ".\\.venv\\Scripts\\python.exe" }} else {{ "python" }}\n'
        f'& $py -m pip install -q websockets psutil\n'
        f'& $py -m vps.node_runner connect --username "{username}" --relay "{base}"\n'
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
        f'if (Test-Path ".\\KeevGO-Distributed-Compute-System") {{ Set-Location ".\\KeevGO-Distributed-Compute-System" }}\n'
        f'$py = if (Test-Path ".\\.venv\\Scripts\\python.exe") {{ ".\\.venv\\Scripts\\python.exe" }} else {{ "python" }}\n'
        f'& $py -m vps.node_runner join "{code}" --relay "{base}"\n'
    )


@app.websocket("/ws/master/{channel_id}")
async def ws_master(websocket: WebSocket, channel_id: str) -> None:
    await websocket.accept()
    _MASTERS.setdefault(channel_id, set()).add(websocket)
    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            target_id = str(msg.get("node_id") or "")
            workers = _WORKERS.get(channel_id, {})
            if target_id and target_id in workers:
                await workers[target_id].send_text(raw)
            else:
                for w_ws in list(workers.values()):
                    await w_ws.send_text(raw)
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
