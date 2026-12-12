"""Minimal async client for the web interface of a Mahlkönig E64 WS grinder.

Flow (reverse engineered, firmware V01.16):
1. ``GET  /login.php``                 -> sets PHPSESSID
2. ``POST /login.php`` (password=...)  -> 302 to /index.php when correct
   (without an owner password set on the grinder, step 1 already yields a
   valid session)
3. ``POST /rest_api/check_session``    -> ``session_valid``
4. ``GET  /rest_api/download_database``-> SQLite file

The grinder uses a self-signed certificate, so TLS verification is disabled
for this host only (the caller provides an aiohttp session for that).
"""

from __future__ import annotations

import asyncio
import html
import re
from dataclasses import dataclass

import aiohttp

from .parser import SQLITE_MAGIC

_TIMEOUT = aiohttp.ClientTimeout(total=20)
_SESSION_VALID = "session_valid"


class E64Error(Exception):
    """Base error."""


class E64ConnectionError(E64Error):
    """Grinder not reachable."""


class E64AuthError(E64Error):
    """Login rejected."""


@dataclass(slots=True)
class DeviceInfo:
    """Static information shown on the grinder's service page."""

    serial: str | None
    model: str | None
    firmware: str | None


def _page_text(page: str) -> str:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", "\n", text)
    text = html.unescape(text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def parse_device_info(page: str) -> DeviceInfo:
    """Extract serial, model and firmware from the service page HTML."""
    text = _page_text(page)

    def value_after(label: str) -> str | None:
        match = re.search(rf"^{re.escape(label)}\n(.+)$", text, flags=re.M)
        return match.group(1).strip() if match else None

    firmware = value_after("FW VERSION")
    if firmware:
        short = re.match(r"(V[\d.]+(?:\s+build\s+#\d+)?)", firmware)
        firmware = short.group(1) if short else firmware
    return DeviceInfo(serial=value_after("S/N"), model=value_after("MODEL"), firmware=firmware)


class E64Client:
    """Talk to one grinder."""

    def __init__(self, session: aiohttp.ClientSession, host: str, password: str | None) -> None:
        self._session = session
        self._base = f"https://{host}"
        self._password = password or ""
        self._lock = asyncio.Lock()
        self._logged_in = False

    async def _request(self, method: str, path: str, **kwargs) -> tuple[int, bytes, str]:
        try:
            async with self._session.request(
                method,
                f"{self._base}{path}",
                ssl=False,
                timeout=_TIMEOUT,
                allow_redirects=False,
                **kwargs,
            ) as resp:
                return resp.status, await resp.read(), resp.headers.get("Location", "")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise E64ConnectionError(f"{method} {path} failed: {err}") from err

    async def _session_valid(self) -> bool:
        _, body, _ = await self._request("POST", "/rest_api/check_session", json={})
        return body.decode(errors="replace").strip() == _SESSION_VALID

    async def login(self) -> None:
        """Create a fresh authenticated session."""
        self._session.cookie_jar.clear()
        self._logged_in = False
        status, _, _ = await self._request("GET", "/login.php")
        if status >= 400:
            raise E64ConnectionError(f"login page returned HTTP {status}")
        if self._password:
            status, _, _ = await self._request(
                "POST",
                "/login.php",
                data={"password": self._password, "login": ""},
            )
            if status >= 500:
                raise E64ConnectionError(f"login returned HTTP {status}")
        if not await self._session_valid():
            raise E64AuthError("Grinder rejected the login")
        self._logged_in = True

    async def async_get_device_info(self) -> DeviceInfo:
        """Read serial, model and firmware from the service page."""
        async with self._lock:
            if not self._logged_in:
                await self.login()
            status, body, _ = await self._request("GET", "/index.php")
            if status != 200:
                await self.login()
                status, body, _ = await self._request("GET", "/index.php")
            if status != 200:
                raise E64ConnectionError(f"service page returned HTTP {status}")
            return parse_device_info(body.decode(errors="replace"))

    async def async_download_database(self) -> bytes:
        """Download the grinder database, logging in again when needed."""
        async with self._lock:
            for attempt in range(2):
                if not self._logged_in:
                    await self.login()
                status, body, _ = await self._request("GET", "/rest_api/download_database")
                if status == 200 and body.startswith(SQLITE_MAGIC):
                    return body
                # Session expired (grinder answers 400 with JSON): log in again.
                self._logged_in = False
                if attempt == 1:
                    raise E64ConnectionError(
                        f"database download failed (HTTP {status}, {len(body)} bytes)"
                    )
            raise E64ConnectionError("database download failed")  # pragma: no cover
