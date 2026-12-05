"""Consented Encrypted Device Bundle & Permanent Access Registration."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import platform
import secrets
import time
from typing import Any, Dict, Optional

from vps.cli_banner import BOLD, CYAN, GREEN, RED, RESET, YELLOW


def default_bundle_dir() -> Path:
    d = Path.home() / ".keevgo"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _derive_key(device_id: str, secret: str) -> bytes:
    seed = f"keevgo-node-v2:{device_id}:{secret}".encode("utf-8")
    return hashlib.sha256(seed).digest()


def _xor_stream(data: bytes, key: bytes, nonce: bytes) -> bytes:
    out = bytearray(len(data))
    counter = 0
    pos = 0
    while pos < len(data):
        block = hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        take = min(len(block), len(data) - pos)
        for i in range(take):
            out[pos + i] = data[pos + i] ^ block[i]
        pos += take
        counter += 1
    return bytes(out)


def create_encrypted_bundle(
    device_id: str,
    channel_id: str,
    relay_url: str,
    channel_secret: str,
    owner_user_id: str = "",
    permanent_access: bool = False,
    bundle_dir: Optional[Path] = None,
) -> Path:
    """Encrypt and sign the consented node access bundle into ~/.keevgo/node_bundle.enc."""
    target_dir = bundle_dir or default_bundle_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "device_id": device_id,
        "channel_id": channel_id,
        "relay_url": relay_url,
        "owner_user_id": owner_user_id,
        "device_token": secrets.token_urlsafe(32),
        "consent_granted": True,
        "permanent_access": bool(permanent_access),
        "granted_at": int(time.time()),
        "hostname": platform.node(),
        "os": platform.system(),
        "arch": platform.machine(),
        "allowed_features": [
            "compute_grid",
            "hardware_inspector",
            "hardware_control",
            "terminal",
            "screen_mirror",
            "agent_studio",
        ],
    }

    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    nonce = secrets.token_bytes(16)
    key = _derive_key(device_id, channel_secret or "keevgo-default-secret")
    ciphertext = _xor_stream(raw, key, nonce)
    mac = hmac.new(key, nonce + ciphertext, hashlib.sha256).digest()

    envelope = {
        "v": 2,
        "device_id": device_id,
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "mac": base64.b64encode(mac).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
    }
    out_path = target_dir / "node_bundle.enc"
    out_path.write_text(json.dumps(envelope, indent=2), encoding="utf-8")
    try:
        os.chmod(out_path, 0o600)
    except Exception:
        pass
    return out_path


def load_encrypted_bundle(
    channel_secret: str,
    bundle_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    path = bundle_path or (default_bundle_dir() / "node_bundle.enc")
    if not path.is_file():
        return None
    env = json.loads(path.read_text(encoding="utf-8"))
    device_id = str(env["device_id"])
    nonce = base64.b64decode(env["nonce"])
    mac = base64.b64decode(env["mac"])
    ciphertext = base64.b64decode(env["ciphertext"])
    key = _derive_key(device_id, channel_secret or "keevgo-default-secret")
    expected_mac = hmac.new(key, nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(mac, expected_mac):
        raise ValueError("Encrypted node bundle integrity check failed (HMAC mismatch)")
    plain = _xor_stream(ciphertext, key, nonce)
    return json.loads(plain.decode("utf-8"))


def request_admin_consent(auto_consent: bool = False) -> tuple[bool, bool]:
    """Prompt device owner/administrator for explicit consent + optional permanent access."""
    if auto_consent:
        return True, True
    print(f"{YELLOW}{BOLD}  Administrator Consent Required:{RESET}")
    print("  KeevGO requests permission to connect this device to your Compute Grid,")
    print("  install the encrypted node bundle (~/.keevgo/node_bundle.enc), and expose")
    print("  hardware telemetry, compute execution, terminal, and screen controls.\n")
    try:
        ans = input(f"  {CYAN}Grant access to this device? [y/N]: {RESET}").strip().lower()
    except EOFError:
        ans = "n"
    if ans not in ("y", "yes"):
        print(f"  {RED}Access declined by administrator.{RESET}")
        return False, False
    try:
        perm = input(f"  {CYAN}Enable permanent auto-reconnect service? [Y/n]: {RESET}").strip().lower()
    except EOFError:
        perm = "y"
    is_perm = perm in ("", "y", "yes")
    print(f"  {GREEN}Consent recorded (permanent={is_perm}).{RESET}\n")
    return True, is_perm
