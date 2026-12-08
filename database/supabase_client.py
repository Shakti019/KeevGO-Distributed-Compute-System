"""Supabase Postgres + GoTrue REST Gateway for KeevGO."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, Optional

import requests

from database.config import DatabaseConfig, load_database_config


class SupabaseGateway:
    """Handles direct Postgres queries (psycopg2) and Supabase Auth REST calls."""

    def __init__(self, config: Optional[DatabaseConfig] = None):
        self.config = config or load_database_config()

    @contextmanager
    def connect_pg(self):
        import psycopg2  # type: ignore

        if not self.config.database_url:
            raise RuntimeError("DATABASE_URL is not configured in .env")
        conn = psycopg2.connect(self.config.database_url, connect_timeout=10)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def test_connection(self) -> Dict[str, Any]:
        """Verify direct Postgres connectivity and return server metadata."""
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                cur.execute("select current_database(), current_user, version();")
                db, usr, ver = cur.fetchone()
        return {"ok": True, "database": db, "user": usr, "version": str(ver).split(",")[0]}

    def apply_schema(self, schema_path: Optional[Path] = None) -> None:
        path = schema_path or (Path(__file__).resolve().parent / "schema.sql")
        sql = path.read_text(encoding="utf-8")
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                cur.execute(sql)

    def ensure_user_records(self, user_id: str, email: str, full_name: str = "", avatar_url: str = "") -> None:
        if not self.config.has_db_url or not user_id:
            return
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    insert into public.user_profiles (id, email, full_name, avatar_url, last_login_at)
                    values (%s, %s, %s, %s, now())
                    on conflict (id) do update
                      set email = excluded.email,
                          full_name = coalesce(nullif(excluded.full_name, ''), public.user_profiles.full_name),
                          avatar_url = coalesce(nullif(excluded.avatar_url, ''), public.user_profiles.avatar_url),
                          last_login_at = now();
                    """,
                    (user_id, email, full_name, avatar_url),
                )
                cur.execute(
                    "insert into public.user_controls (user_id) values (%s) on conflict (user_id) do nothing;",
                    (user_id,),
                )

    def ensure_direct_google_user(
        self, sub: str, email: str, full_name: str = "", avatar_url: str = ""
    ) -> str:
        import uuid

        uid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"google:{sub or email}"))
        if not self.config.has_db_url:
            return uid
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                if email:
                    cur.execute("select id::text from auth.users where lower(email) = lower(%s) limit 1", (email,))
                    existing = cur.fetchone()
                    if existing and existing[0]:
                        uid = str(existing[0])
                cur.execute(
                    """
                    insert into auth.users (id, instance_id, aud, role, email, created_at, updated_at)
                    values (%s::uuid, '00000000-0000-0000-0000-000000000000'::uuid, 'authenticated', 'authenticated', %s, now(), now())
                    on conflict (id) do update set email = coalesce(nullif(excluded.email, ''), auth.users.email), updated_at = now();
                    """,
                    (uid, email),
                )
        self.ensure_user_records(uid, email, full_name, avatar_url)
        return uid

    def fetch_user_controls(self, user_id: str, access_token: str = "") -> Optional[Dict[str, Any]]:
        """Fetch user_controls row via direct Postgres (or REST fallback)."""
        if self.config.has_db_url and user_id:
            try:
                with self.connect_pg() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            select status, ban_reason, banned_until, plan_tier,
                                   max_devices, daily_task_limit, daily_agent_runs_limit,
                                   allow_gateway, allow_add_device, allow_screen_mirror,
                                   allow_remote_input, allow_hardware_inspector, allow_hardware_control,
                                   allow_agent_studio, allow_terminal, allow_ai_browser,
                                   allow_model_download, force_logout_before
                            from public.user_controls
                            where user_id = %s
                            """,
                            (user_id,),
                        )
                        row = cur.fetchone()
                        if not row:
                            return None
                        cols = [
                            "status", "ban_reason", "banned_until", "plan_tier",
                            "max_devices", "daily_task_limit", "daily_agent_runs_limit",
                            "allow_gateway", "allow_add_device", "allow_screen_mirror",
                            "allow_remote_input", "allow_hardware_inspector", "allow_hardware_control",
                            "allow_agent_studio", "allow_terminal", "allow_ai_browser",
                            "allow_model_download", "force_logout_before",
                        ]
                        data = dict(zip(cols, row))
                        for dt_col in ("banned_until", "force_logout_before"):
                            if isinstance(data.get(dt_col), datetime):
                                data[dt_col] = data[dt_col].astimezone(timezone.utc).timestamp()

                        cur.execute(
                            """
                            select tasks_count, agent_runs_count
                            from public.user_usage_daily
                            where user_id = %s and usage_date = %s
                            """,
                            (user_id, date.today()),
                        )
                        usage_row = cur.fetchone()
                        data["tasks_today"] = int(usage_row[0]) if usage_row else 0
                        data["agent_runs_today"] = int(usage_row[1]) if usage_row else 0
                        return data
            except Exception:
                pass

        if self.config.supabase_url and self.config.supabase_anon_key and access_token:
            try:
                resp = requests.get(
                    f"{self.config.supabase_url}/rest/v1/user_controls",
                    params={"user_id": f"eq.{user_id}", "select": "*"},
                    headers={
                        "apikey": self.config.supabase_anon_key,
                        "Authorization": f"Bearer {access_token}",
                    },
                    timeout=8,
                )
                if resp.ok:
                    arr = resp.json()
                    if isinstance(arr, list) and arr:
                        return arr[0]
            except Exception:
                pass
        return None

    def increment_daily_usage(self, user_id: str, is_agent_run: bool = False) -> None:
        if not self.config.has_db_url or not user_id:
            return
        try:
            with self.connect_pg() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        insert into public.user_usage_daily (user_id, usage_date, tasks_count, agent_runs_count)
                        values (%s, %s, %s, %s)
                        on conflict (user_id, usage_date) do update
                          set tasks_count = public.user_usage_daily.tasks_count + %s,
                              agent_runs_count = public.user_usage_daily.agent_runs_count + %s;
                        """,
                        (
                            user_id,
                            date.today(),
                            1,
                            1 if is_agent_run else 0,
                            1,
                            1 if is_agent_run else 0,
                        ),
                    )
        except Exception:
            pass

    def exchange_oauth_code(self, auth_code: str, code_verifier: str) -> Dict[str, Any]:
        if not self.config.supabase_url:
            raise RuntimeError("SUPABASE_URL not configured")
        headers = {"Content-Type": "application/json"}
        if self.config.supabase_anon_key:
            headers["apikey"] = self.config.supabase_anon_key
        resp = requests.post(
            f"{self.config.supabase_url}/auth/v1/token?grant_type=pkce",
            json={"auth_code": auth_code, "code_verifier": code_verifier},
            headers=headers,
            timeout=15,
        )
        if not resp.ok:
            raise RuntimeError(f"OAuth token exchange failed: {resp.text}")
        return resp.json()

    def fetch_auth_user(self, access_token: str) -> Dict[str, Any]:
        if not self.config.supabase_url or not access_token:
            return {}
        headers = {"Authorization": f"Bearer {access_token}"}
        if self.config.supabase_anon_key:
            headers["apikey"] = self.config.supabase_anon_key
        resp = requests.get(
            f"{self.config.supabase_url}/auth/v1/user",
            headers=headers,
            timeout=10,
        )
        return resp.json() if resp.ok else {}

    def exchange_direct_google_code(
        self, code: str, code_verifier: str, redirect_uri: str
    ) -> Dict[str, Any]:
        resp = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": self.config.google_client_id,
                "client_secret": self.config.google_client_secret,
                "code": code,
                "code_verifier": code_verifier,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=15,
        )
        if not resp.ok:
            raise RuntimeError(f"Google OAuth token exchange failed: {resp.text}")
        tok = resp.json()
        access_token = str(tok.get("access_token") or "")
        info_resp = requests.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10,
        )
        if not info_resp.ok:
            raise RuntimeError(f"Google userinfo fetch failed: {info_resp.text}")
        info = info_resp.json()
        return {"token": tok, "userinfo": info}

    def create_join_token(
        self,
        code: str,
        owner_user_id: Optional[str],
        channel_id: str,
        relay_url: str,
        channel_secret: str = "",
        ttl_minutes: int = 30,
        max_uses: int = 0,
    ) -> Dict[str, Any]:
        """Store a short expiring Command-Mode join code in Supabase."""
        if not self.config.has_db_url:
            raise RuntimeError("DATABASE_URL not configured")
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    insert into public.join_tokens (code, owner_user_id, channel_id, relay_url, channel_secret, expires_at, max_uses)
                    values (%s, %s, %s, %s, %s, now() + (%s || ' minutes')::interval, %s)
                    on conflict (code) do update
                      set channel_id = excluded.channel_id,
                          relay_url = excluded.relay_url,
                          channel_secret = excluded.channel_secret,
                          expires_at = excluded.expires_at,
                          max_uses = excluded.max_uses,
                          uses_count = 0;
                    """,
                    (code, owner_user_id or None, channel_id, relay_url, channel_secret, str(int(ttl_minutes)), int(max_uses)),
                )
        return {"code": code, "channel_id": channel_id, "relay_url": relay_url}

    def resolve_join_token(self, code: str) -> Optional[Dict[str, Any]]:
        if not self.config.has_db_url or not code:
            return None
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    select code, owner_user_id::text, channel_id, relay_url, channel_secret, expires_at, max_uses, uses_count
                    from public.join_tokens
                    where upper(code) = upper(%s)
                      and expires_at > now()
                      and (max_uses <= 0 or uses_count < max_uses)
                    limit 1;
                    """,
                    (code.strip(),),
                )
                row = cur.fetchone()
                if not row:
                    return None
                cur.execute(
                    "update public.join_tokens set uses_count = uses_count + 1 where code = %s;",
                    (row[0],),
                )
                return {
                    "code": row[0],
                    "owner_user_id": row[1],
                    "channel_id": row[2],
                    "relay_url": row[3],
                    "channel_secret": row[4],
                    "max_uses": row[6],
                    "uses_count": row[7] + 1,
                }

    def register_global_device(
        self,
        device_id: str,
        owner_user_id: Optional[str],
        hostname: str,
        os_name: str,
        arch: str,
        gpu_summary: str,
        device_token_hash: str,
        permanent_access: bool = False,
    ) -> None:
        if not self.config.has_db_url:
            return
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    insert into public.devices (device_id, owner_user_id, hostname, os, arch, gpu_summary, device_token_hash, consent_granted, permanent_access, status, last_seen)
                    values (%s, %s, %s, %s, %s, %s, %s, true, %s, 'online', now())
                    on conflict (device_id) do update
                      set owner_user_id = coalesce(excluded.owner_user_id, public.devices.owner_user_id),
                          hostname = excluded.hostname,
                          os = excluded.os,
                          arch = excluded.arch,
                          gpu_summary = excluded.gpu_summary,
                          device_token_hash = excluded.device_token_hash,
                          permanent_access = excluded.permanent_access,
                          status = 'online',
                          last_seen = now();
                    """,
                    (device_id, owner_user_id or None, hostname, os_name, arch, gpu_summary, device_token_hash, bool(permanent_access)),
                )

    def _ensure_relay_approved_table(self, cur) -> None:
        cur.execute(
            """
            create table if not exists public.relay_approved_nodes (
                channel_id text not null,
                node_id text not null,
                name text not null default '',
                os text not null default 'linux',
                capabilities_json text not null default '{}',
                approved_at bigint not null default 0,
                primary key (channel_id, node_id)
            );
            """
        )

    def save_approved_node(self, channel_id: str, node_id: str, meta: Dict[str, Any]) -> None:
        if not self.config.has_db_url or not channel_id or not node_id:
            return
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                self._ensure_relay_approved_table(cur)
                cur.execute(
                    """
                    insert into public.relay_approved_nodes (channel_id, node_id, name, os, capabilities_json, approved_at)
                    values (%s, %s, %s, %s, %s, %s)
                    on conflict (channel_id, node_id) do update
                      set name = excluded.name,
                          os = excluded.os,
                          capabilities_json = excluded.capabilities_json,
                          approved_at = excluded.approved_at;
                    """,
                    (
                        channel_id,
                        node_id,
                        str(meta.get("name") or node_id),
                        str(meta.get("os") or "linux"),
                        json.dumps(meta.get("capabilities") or {}),
                        int(meta.get("approved_at") or 0),
                    ),
                )

    def remove_approved_node(self, channel_id: str, node_id: str) -> None:
        if not self.config.has_db_url or not channel_id or not node_id:
            return
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                self._ensure_relay_approved_table(cur)
                cur.execute(
                    "delete from public.relay_approved_nodes where channel_id = %s and node_id = %s;",
                    (channel_id, node_id),
                )

    def load_approved_nodes(self) -> Dict[str, Dict[str, Dict[str, Any]]]:
        out: Dict[str, Dict[str, Dict[str, Any]]] = {}
        if not self.config.has_db_url:
            return out
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                self._ensure_relay_approved_table(cur)
                cur.execute(
                    "select channel_id, node_id, name, os, capabilities_json, approved_at from public.relay_approved_nodes;"
                )
                for ch, nid, name, os_name, caps_json, approved_at in cur.fetchall():
                    try:
                        caps = json.loads(caps_json or "{}")
                    except Exception:
                        caps = {}
                    out.setdefault(str(ch), {})[str(nid)] = {
                        "node_id": str(nid),
                        "name": str(name or nid),
                        "os": str(os_name or "linux"),
                        "capabilities": caps if isinstance(caps, dict) else {},
                        "approved_at": int(approved_at or 0),
                    }
        return out

    def _ensure_scanner_table(self, cur) -> None:
        cur.execute(
            """
            create table if not exists public.relay_scanner_devices (
                channel_id text not null,
                device_id text not null,
                hostname text not null default '',
                os text not null default 'Windows',
                mac_addr text not null default '',
                screen_locked boolean not null default false,
                keep_awake boolean not null default false,
                stage text not null default 'offline',
                cpu_pct double precision not null default 0,
                ram_pct double precision not null default 0,
                last_seen bigint not null default 0,
                primary key (channel_id, device_id)
            );
            """
        )

    def upsert_scanner_device(self, channel_id: str, device_id: str, meta: Dict[str, Any]) -> None:
        if not self.config.has_db_url or not channel_id or not device_id:
            return
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                self._ensure_scanner_table(cur)
                cur.execute(
                    """
                    insert into public.relay_scanner_devices
                        (channel_id, device_id, hostname, os, mac_addr, screen_locked, keep_awake, stage, cpu_pct, ram_pct, last_seen)
                    values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    on conflict (channel_id, device_id) do update
                      set hostname = excluded.hostname,
                          os = excluded.os,
                          mac_addr = case when excluded.mac_addr <> '' then excluded.mac_addr else public.relay_scanner_devices.mac_addr end,
                          screen_locked = excluded.screen_locked,
                          keep_awake = excluded.keep_awake,
                          stage = excluded.stage,
                          cpu_pct = excluded.cpu_pct,
                          ram_pct = excluded.ram_pct,
                          last_seen = excluded.last_seen;
                    """,
                    (
                        channel_id,
                        device_id,
                        str(meta.get("name") or meta.get("hostname") or device_id),
                        str(meta.get("os") or "Windows"),
                        str(meta.get("mac_addr") or ""),
                        bool(meta.get("screen_locked", False)),
                        bool(meta.get("keep_awake", False)),
                        str(meta.get("stage") or "online"),
                        float(meta.get("cpu_pct") or 0.0),
                        float(meta.get("ram_pct") or 0.0),
                        int(meta.get("last_seen") or 0),
                    ),
                )

    def load_scanner_devices(self, channel_id: Optional[str] = None) -> Dict[str, Dict[str, Dict[str, Any]]]:
        out: Dict[str, Dict[str, Dict[str, Any]]] = {}
        if not self.config.has_db_url:
            return out
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                self._ensure_scanner_table(cur)
                if channel_id:
                    cur.execute(
                        "select channel_id, device_id, hostname, os, mac_addr, screen_locked, keep_awake, stage, cpu_pct, ram_pct, last_seen from public.relay_scanner_devices where channel_id = %s;",
                        (channel_id,),
                    )
                else:
                    cur.execute(
                        "select channel_id, device_id, hostname, os, mac_addr, screen_locked, keep_awake, stage, cpu_pct, ram_pct, last_seen from public.relay_scanner_devices;"
                    )
                for ch, did, host, os_name, mac, locked, awake, stage, cpu, ram, ls in cur.fetchall():
                    out.setdefault(str(ch), {})[str(did)] = {
                        "node_id": str(did),
                        "name": str(host or did),
                        "os": str(os_name or "Windows"),
                        "mac_addr": str(mac or ""),
                        "screen_locked": bool(locked),
                        "keep_awake": bool(awake),
                        "stage": str(stage or "offline"),
                        "cpu_pct": float(cpu or 0.0),
                        "ram_pct": float(ram or 0.0),
                        "last_seen": int(ls or 0),
                    }
        return out

    def list_global_devices(self, owner_user_id: Optional[str] = None) -> list[Dict[str, Any]]:
        if not self.config.has_db_url:
            return []
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                if owner_user_id:
                    cur.execute(
                        "select device_id, hostname, os, arch, gpu_summary, permanent_access, status, last_seen from public.devices where owner_user_id = %s order by last_seen desc;",
                        (owner_user_id,),
                    )
                else:
                    cur.execute(
                        "select device_id, hostname, os, arch, gpu_summary, permanent_access, status, last_seen from public.devices order by last_seen desc limit 50;"
                    )
                cols = [d[0] for d in cur.description]
                out = []
                for row in cur.fetchall():
                    item = dict(zip(cols, row))
                    if item.get("last_seen"):
                        item["last_seen"] = str(item["last_seen"])
                    out.append(item)
                return out

    def resolve_user_by_handle(self, handle: str) -> Optional[Dict[str, Any]]:
        """Resolve a KeevGO username or email (e.g. 'kshaktisingh111' or full email) to user_id."""
        clean = (handle or "").strip().lower()
        if not clean or not self.config.has_db_url:
            return None
        with self.connect_pg() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    select p.id::text, p.email, p.full_name, coalesce(c.status, 'active')
                    from public.user_profiles p
                    left join public.user_controls c on c.user_id = p.id
                    where lower(p.email) = %s
                       or lower(split_part(p.email, '@', 1)) = %s
                       or lower(replace(p.full_name, ' ', '')) = %s
                    limit 1;
                    """,
                    (clean, clean, clean),
                )
                row = cur.fetchone()
                if not row:
                    return None
                return {
                    "user_id": row[0],
                    "email": row[1],
                    "full_name": row[2],
                    "status": row[3],
                }
