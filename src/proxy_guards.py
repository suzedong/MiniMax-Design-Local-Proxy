from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from fastapi.responses import JSONResponse


def normalize_origin(value: str) -> str | None:
    if value == "null":
        return value
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            return None
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        hostname = parsed.hostname.lower()
        if ":" in hostname:
            hostname = f"[{hostname}]"
        return f"{parsed.scheme.lower()}://{hostname}:{port}"
    except ValueError:
        return None


class LoopbackRequestGuardMiddleware:
    def __init__(
        self,
        app: Any,
        *,
        enabled: bool,
        allowed_hosts: set[str],
        allowed_origins: set[str],
    ):
        self.app = app
        self.enabled = enabled
        self.allowed_hosts = allowed_hosts
        self.allowed_origins = allowed_origins

    async def _reject(self, scope, receive, send, status_code: int, message: str) -> None:
        response = JSONResponse(
            status_code=status_code,
            content={
                "detail": message,
                "base_resp": {"status_code": status_code, "status_msg": message},
            },
            headers={"connection": "close"},
        )
        await response(scope, receive, send)

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or not self.enabled:
            await self.app(scope, receive, send)
            return

        host_values = [
            value
            for key, value in scope.get("headers", [])
            if key.lower() in {b"host", b":authority"}
        ]
        if len(host_values) != 1:
            await self._reject(scope, receive, send, 400, "缺少唯一的 Host 请求头")
            return
        host = host_values[0].decode("latin-1").lower()
        if host not in self.allowed_hosts:
            await self._reject(scope, receive, send, 400, "Host 不在允许列表中")
            return

        origin_values = [
            value for key, value in scope.get("headers", []) if key.lower() == b"origin"
        ]
        if len(origin_values) > 1:
            await self._reject(scope, receive, send, 403, "Origin 请求头无效")
            return
        if origin_values:
            origin = normalize_origin(origin_values[0].decode("latin-1"))
            if origin is None or origin not in self.allowed_origins:
                await self._reject(scope, receive, send, 403, "请求来源不在允许列表中")
                return

        await self.app(scope, receive, send)
