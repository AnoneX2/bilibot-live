# -*- coding: utf-8 -*-
"""Password authentication for the local web control panel."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from aiohttp import web

def request_secure_cookie(request: web.Request) -> bool:
    return request.scheme == "https" or request.headers.get("X-Forwarded-Proto", "").lower() == "https"


COOKIE_NAME = "bilibot_panel_session"
SESSION_TTL_SEC = 12 * 60 * 60
MIN_PASSWORD_LENGTH = 12
PBKDF2_ITERATIONS = 600_000


class PanelAuth:
    """Stores only a salted password hash; session tokens stay in memory."""

    def __init__(self, path_provider):
        self._path_provider = path_provider
        self._sessions: dict[str, float] = {}
        self._lock = asyncio.Lock()
        self._attempts: dict[str, tuple[int, float]] = {}

    @property
    def path(self) -> Path:
        return Path(self._path_provider()) / "panel_auth.json"

    def _read(self) -> dict[str, Any] | None:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(value, dict) and value.get("salt") and value.get("password_hash"):
                return value
        except (OSError, ValueError, TypeError):
            pass
        return None

    def configured(self) -> bool:
        return self._read() is not None

    @staticmethod
    def _hash(password: str, salt: bytes) -> str:
        return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS).hex()

    @staticmethod
    def validate_password(password: str) -> str | None:
        if len(password) < MIN_PASSWORD_LENGTH:
            return f"密码至少需要 {MIN_PASSWORD_LENGTH} 个字符"
        if len(password) > 1024:
            return "密码不能超过 1024 个字符"
        return None

    def authenticated(self, request: web.Request) -> bool:
        token = request.cookies.get(COOKIE_NAME, "")
        expiry = self._sessions.get(token, 0)
        if not expiry:
            return False
        if expiry <= time.time():
            self._sessions.pop(token, None)
            return False
        return True

    def issue_cookie(self, request: web.Request, response: web.Response) -> None:
        token = secrets.token_urlsafe(32)
        self._sessions[token] = time.time() + SESSION_TTL_SEC
        response.set_cookie(
            COOKIE_NAME, token, max_age=SESSION_TTL_SEC, httponly=True,
            secure=request_secure_cookie(request), samesite="Strict", path="/",
        )

    async def setup(self, password: str) -> str | None:
        error = self.validate_password(password)
        if error:
            return error
        async with self._lock:
            if self.path.exists():
                return "密码文件已存在；请登录或人工检查认证文件"
            salt = secrets.token_bytes(16)
            password_hash = await asyncio.to_thread(self._hash, password, salt)
            payload = {"version": 1, "salt": salt.hex(), "password_hash": password_hash}
            path = self.path
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_name(path.name + ".tmp-" + secrets.token_hex(6))
            try:
                fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(payload, handle)
                    handle.flush()
                    os.fsync(handle.fileno())
                # Hard-link is atomic and fails if another panel process won first setup.
                os.link(temp, path)
                try:
                    os.chmod(path, 0o600)
                except OSError:
                    pass
            except FileExistsError:
                return "密码文件已存在；请登录或人工检查认证文件"
            finally:
                try:
                    temp.unlink()
                except OSError:
                    pass
        return None

    def _rate_limited(self, client: str) -> bool:
        count, until = self._attempts.get(client, (0, 0.0))
        if until > time.time():
            return True
        if until:
            self._attempts.pop(client, None)
        return False

    async def login(self, client: str, password: str) -> str | None:
        if self._rate_limited(client):
            return "登录尝试过多，请稍后再试"
        stored = self._read()
        valid = False
        if stored:
            try:
                salt = bytes.fromhex(stored["salt"])
                candidate = await asyncio.to_thread(self._hash, password, salt)
                valid = hmac.compare_digest(candidate, stored["password_hash"])
            except (ValueError, TypeError, KeyError):
                valid = False
        if not valid:
            count, _until = self._attempts.get(client, (0, 0.0))
            count += 1
            self._attempts[client] = (count, time.time() + 300 if count >= 5 else 0.0)
            return "密码错误" if stored else "尚未设置密码"
        self._attempts.pop(client, None)
        return None

    async def change_password(self, old_password: str, new_password: str) -> str | None:
        error = self.validate_password(new_password)
        if error:
            return error
        stored = self._read()
        if not stored:
            return "尚未设置密码"
        try:
            salt = bytes.fromhex(stored["salt"])
            candidate = await asyncio.to_thread(self._hash, old_password, salt)
            valid = hmac.compare_digest(candidate, stored["password_hash"])
        except (ValueError, TypeError, KeyError):
            valid = False
        if not valid:
            return "当前密码错误"
        new_salt = secrets.token_bytes(16)
        new_hash = await asyncio.to_thread(self._hash, new_password, new_salt)
        payload = {"version": 1, "salt": new_salt.hex(), "password_hash": new_hash}
        path = self.path
        temp = path.with_name(path.name + ".tmp-" + secrets.token_hex(6))
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
        finally:
            try:
                temp.unlink()
            except OSError:
                pass
        self._sessions.clear()
        return None

    def logout(self, request: web.Request, response: web.Response) -> None:
        token = request.cookies.get(COOKIE_NAME, "")
        self._sessions.pop(token, None)
        response.del_cookie(COOKIE_NAME, path="/", samesite="Strict")


def auth_middleware(auth_provider):
    @web.middleware
    async def middleware(request: web.Request, handler):
        # Disallow cross-origin browser writes (including unauthenticated login/setup).
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("Origin")
            if origin:
                scheme = request.headers.get("X-Forwarded-Proto", request.scheme).split(",", 1)[0].strip().lower()
                expected = f"{scheme}://{request.host}"
                if origin.rstrip("/") != expected.rstrip("/"):
                    return web.json_response({"ok": False, "message": "跨站请求已拒绝"}, status=403)
        if request.path.startswith("/api/") and request.path not in {
            "/api/health", "/api/auth/status", "/api/auth/setup", "/api/auth/login"
        }:
            auth = auth_provider(request)
            if not auth.configured():
                return web.json_response({"ok": False, "message": "请先设置面板密码"}, status=428)
            if not auth.authenticated(request):
                return web.json_response({"ok": False, "message": "请先登录控制面板"}, status=401)
        response = await handler(request)
        if request.path == "/" or request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "same-origin"
        return response
    return middleware
