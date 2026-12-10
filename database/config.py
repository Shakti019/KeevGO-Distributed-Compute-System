"""Configuration loader for KeevGO Supabase & Google Auth (7-day TTL)."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import sys

try:
    from dotenv import load_dotenv
except Exception:
    load_dotenv = None  # type: ignore

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SESSION_TTL_DAYS = 7


@dataclass(frozen=True)
class DatabaseConfig:
    supabase_url: str
    supabase_anon_key: str
    database_url: str
    session_ttl_seconds: int
    session_file: Path
    google_client_id: str = ""
    google_client_secret: str = ""

    @property
    def has_db_url(self) -> bool:
        return bool(self.database_url)

    @property
    def has_supabase_auth(self) -> bool:
        return bool(self.supabase_url)

    @property
    def has_direct_google(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)


def load_database_config() -> DatabaseConfig:
    try:
        import base64
        import json
        from database._embedded_cfg import EMBEDDED_B64  # type: ignore
        raw_cfg = json.loads(base64.b64decode(EMBEDDED_B64).decode("utf-8"))
        for k, v in raw_cfg.items():
            if v and not os.getenv(k):
                os.environ[k] = str(v)
    except Exception:
        pass

    env_path = ROOT_DIR / ".env"
    if load_dotenv is not None and env_path.is_file():
        load_dotenv(dotenv_path=env_path, override=False)

    ttl_days = DEFAULT_SESSION_TTL_DAYS
    try:
        ttl_days = max(1, int(os.getenv("KEEVGO_SESSION_TTL_DAYS", str(DEFAULT_SESSION_TTL_DAYS))))
    except Exception:
        ttl_days = DEFAULT_SESSION_TTL_DAYS

    if getattr(sys, "frozen", False):
        sess_dir = Path.home() / ".keevgo"
        sess_dir.mkdir(parents=True, exist_ok=True)
        sess_file = sess_dir / ".shac-user-session.json"
    else:
        sess_file = ROOT_DIR / ".shac-user-session.json"

    return DatabaseConfig(
        supabase_url=os.getenv("SUPABASE_URL", "").strip().rstrip("/"),
        supabase_anon_key=os.getenv("SUPABASE_ANON_KEY", "").strip(),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        session_ttl_seconds=ttl_days * 86400,
        session_file=sess_file,
        google_client_id=os.getenv("GOOGLE_CLIENT_ID", "").strip(),
        google_client_secret=os.getenv("GOOGLE_CLIENT_SECRET", "").strip(),
    )
