"""Parola korumali oturum yonetimi (HMAC-SHA256 imzali HttpOnly cerez)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from server.config import Settings


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


class SessionManager:
    """Dis kutuphaneye ihtiyac duymadan imzali oturum anahtarlari uretir ve dogrular."""

    def __init__(self, settings: Settings) -> None:
        self._username = settings.admin_username
        self._password = settings.admin_password
        self._secret = settings.session_secret.encode("utf-8")
        self._ttl_seconds = max(60, settings.session_ttl_seconds)
        self.cookie_name = settings.session_cookie_name

    @property
    def ttl_seconds(self) -> int:
        return self._ttl_seconds

    def verify_credentials(self, username: str, password: str) -> bool:
        """Zamanlama saldirisina karsi sabit sureli kimlik kontrolu."""
        user_ok = hmac.compare_digest(username.encode("utf-8"), self._username.encode("utf-8"))
        pass_ok = hmac.compare_digest(password.encode("utf-8"), self._password.encode("utf-8"))
        return user_ok and pass_ok

    def create_token(self, username: str, session_id: int | None = None) -> str:
        now = int(time.time())
        payload: dict[str, object] = {
            "sub": username,
            "iat": now,
            "exp": now + self._ttl_seconds,
            "nonce": secrets.token_hex(8),
        }
        if session_id is not None:
            payload["sid"] = session_id
        payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        sig = hmac.new(self._secret, payload_b64.encode("ascii"), hashlib.sha256).digest()
        return f"{payload_b64}.{_b64url_encode(sig)}"

    def verify_token_payload(self, token: str | None) -> tuple[str, int | None] | None:
        """Gecerli oturum varsa (kullanici_adi, oturum_id) dondurur, yoksa None."""
        if not token or "." not in token:
            return None
        parts = token.split(".", 1)
        if len(parts) != 2:
            return None
        payload_b64, sig_b64 = parts
        expected_sig = hmac.new(self._secret, payload_b64.encode("ascii"), hashlib.sha256).digest()
        try:
            provided_sig = _b64url_decode(sig_b64)
        except Exception:
            return None
        if not hmac.compare_digest(provided_sig, expected_sig):
            return None

        try:
            payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        except Exception:
            return None

        exp = payload.get("exp")
        sub = payload.get("sub")
        sid = payload.get("sid")
        if not isinstance(exp, int) or not isinstance(sub, str):
            return None
        if exp < int(time.time()):
            return None
        return sub, sid if isinstance(sid, int) else None

    def verify_token(self, token: str | None) -> str | None:
        """Gecerli oturum varsa kullanici adini, yoksa None dondurur."""
        parsed = self.verify_token_payload(token)
        return parsed[0] if parsed is not None else None
