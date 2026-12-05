"""Central User Control & Feature Governance (Ban, Limits, Feature Kill-Switches)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import threading
import time
from typing import Any, Dict, Optional, Tuple

from database.google_auth import GoogleAuthManager
from database.supabase_client import SupabaseGateway


@dataclass
class UserControlPolicy:
    status: str = "active"  # active | suspended | banned
    ban_reason: str = ""
    banned_until: Optional[float] = None
    plan_tier: str = "pro"
    max_devices: int = 10
    daily_task_limit: int = 500
    daily_agent_runs_limit: int = 50
    tasks_today: int = 0
    agent_runs_today: int = 0
    allow_gateway: bool = True
    allow_add_device: bool = True
    allow_screen_mirror: bool = True
    allow_remote_input: bool = True
    allow_hardware_inspector: bool = True
    allow_hardware_control: bool = True
    allow_agent_studio: bool = True
    allow_terminal: bool = True
    allow_ai_browser: bool = True
    allow_model_download: bool = True
    force_logout_before: Optional[float] = None

    def is_restricted(self) -> Tuple[bool, str]:
        if self.status == "banned":
            return True, self.ban_reason or "Your account has been banned by the administrator."
        if self.status == "suspended":
            if self.banned_until and time.time() > self.banned_until:
                return False, ""
            return True, self.ban_reason or "Your account is currently suspended."
        return False, ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UserControlManager:
    """Synchronizes and enforces per-user bans, feature flags, and usage limits."""

    def __init__(
        self,
        auth_manager: Optional[GoogleAuthManager] = None,
        gateway: Optional[SupabaseGateway] = None,
    ):
        self.gateway = gateway or SupabaseGateway()
        self.auth = auth_manager or GoogleAuthManager(gateway=self.gateway)
        self._lock = threading.Lock()
        self._policy = UserControlPolicy()
        self._last_sync = 0.0

    def sync(self, force: bool = False) -> UserControlPolicy:
        session = self.auth.load_session()
        if not session:
            return self._policy
        now = time.time()
        if not force and (now - self._last_sync) < 10:
            return self._policy

        row = self.gateway.fetch_user_controls(
            str(session.get("user_id") or ""),
            str(session.get("access_token") or ""),
        )
        if row:
            force_before = row.get("force_logout_before")
            issued_at = float(session.get("issued_at") or 0)
            if force_before and float(force_before) > issued_at:
                self.auth.clear_session()
                self.auth.last_error = "Session revoked by administrator. Please sign in again."
                return UserControlPolicy(status="suspended", ban_reason=self.auth.last_error)

            with self._lock:
                self._policy = UserControlPolicy(
                    status=str(row.get("status") or "active"),
                    ban_reason=str(row.get("ban_reason") or ""),
                    banned_until=row.get("banned_until"),
                    plan_tier=str(row.get("plan_tier") or "pro"),
                    max_devices=int(row.get("max_devices") if row.get("max_devices") is not None else 10),
                    daily_task_limit=int(row.get("daily_task_limit") if row.get("daily_task_limit") is not None else 500),
                    daily_agent_runs_limit=int(row.get("daily_agent_runs_limit") if row.get("daily_agent_runs_limit") is not None else 50),
                    tasks_today=int(row.get("tasks_today") or 0),
                    agent_runs_today=int(row.get("agent_runs_today") or 0),
                    allow_gateway=bool(row.get("allow_gateway", True)),
                    allow_add_device=bool(row.get("allow_add_device", True)),
                    allow_screen_mirror=bool(row.get("allow_screen_mirror", True)),
                    allow_remote_input=bool(row.get("allow_remote_input", True)),
                    allow_hardware_inspector=bool(row.get("allow_hardware_inspector", True)),
                    allow_hardware_control=bool(row.get("allow_hardware_control", True)),
                    allow_agent_studio=bool(row.get("allow_agent_studio", True)),
                    allow_terminal=bool(row.get("allow_terminal", True)),
                    allow_ai_browser=bool(row.get("allow_ai_browser", True)),
                    allow_model_download=bool(row.get("allow_model_download", True)),
                    force_logout_before=force_before,
                )
                self._last_sync = now
        return self._policy

    def check_permission(self, feature_key: str, active_devices: int = 0) -> Tuple[bool, str]:
        session = self.auth.load_session()
        if not session:
            return False, "Google authentication required."

        policy = self.sync()
        restricted, msg = policy.is_restricted()
        if restricted:
            return False, msg

        if feature_key == "approve_node" and policy.max_devices >= 0 and active_devices >= policy.max_devices:
            return False, f"Device limit reached ({policy.max_devices} max on {policy.plan_tier} plan)."

        if feature_key == "allow_agent_studio" and policy.daily_agent_runs_limit >= 0:
            if policy.agent_runs_today >= policy.daily_agent_runs_limit:
                return False, f"Daily Agent Studio limit reached ({policy.daily_agent_runs_limit}/day)."

        if policy.daily_task_limit >= 0 and policy.tasks_today >= policy.daily_task_limit:
            if feature_key in ("allow_agent_studio", "allow_hardware_control", "allow_terminal"):
                return False, f"Daily task quota reached ({policy.daily_task_limit}/day)."

        if hasattr(policy, feature_key) and not bool(getattr(policy, feature_key)):
            return False, f"Feature '{feature_key}' is disabled for your account."

        return True, ""

    def record_usage(self, is_agent_run: bool = False) -> None:
        session = self.auth.load_session()
        if not session:
            return
        with self._lock:
            self._policy.tasks_today += 1
            if is_agent_run:
                self._policy.agent_runs_today += 1
        self.gateway.increment_daily_usage(str(session.get("user_id") or ""), is_agent_run=is_agent_run)

    def get_auth_state(self) -> Dict[str, Any]:
        session = self.auth.load_session()
        if not session:
            return {
                "authenticated": False,
                "user": None,
                "controls": self._policy.to_dict(),
                "ttl_days_remaining": 0.0,
                "restricted": False,
                "restriction_reason": "",
                "auth_error": self.auth.last_error,
            }
        policy = self.sync()
        restricted, reason = policy.is_restricted()
        return {
            "authenticated": True,
            "user": {
                "user_id": session.get("user_id", ""),
                "email": session.get("email", ""),
                "full_name": session.get("full_name", ""),
                "avatar_url": session.get("avatar_url", ""),
            },
            "controls": policy.to_dict(),
            "ttl_days_remaining": self.auth.ttl_remaining_days(),
            "restricted": restricted,
            "restriction_reason": reason,
            "auth_error": self.auth.last_error,
        }
