"""Minimal async client for the web interface of a Mahlkönig E64 WS grinder.

Flow (reverse engineered, firmware V01.16):
1. ``GET  /login.php``                  -> sets PHPSESSID
2. ``POST /login.php`` (password=...)   -> 302 to /index.php when correct
   (without an owner password on the grinder, step 1 already yields a session)
3. ``POST /rest_api/check_session``     -> ``session_valid``
4. ``GET  /rest_api/download_database`` -> SQLite file

The grinder uses a self-signed certificate. Instead of disabling TLS checks
completely, the certificate is pinned on first use (SHA-256 fingerprint) and
every later request is only accepted from exactly that certificate.

This module has no Home Assistant dependency.
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass
import hashlib
import html
import re
import ssl
from typing import Any

import aiohttp

from .const import MAX_DOWNLOAD_BYTES
from .parser import SQLITE_MAGIC

_TIMEOUT = aiohttp.ClientTimeout(total=30)
_TLS_TIMEOUT = 15  # seconds, certificate check during setup
_SESSION_VALID = "session_valid"
_PAGE_LIMIT = 1024 * 1024  # service page / API answers are a few KB


class E64Error(Exception):
    """Base error."""


class E64ConnectionError(E64Error):
    """Grinder not reachable or answered unexpectedly."""


class E64AuthError(E64Error):
    """Login rejected."""


class E64CertificateError(E64Error):
    """The grinder presented a different certificate than the pinned one."""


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


HOSTNAME_PREFIX = "hemrohsg"
# Network names the grinder was seen with: hemrohsg<serial>, or "Mahlkoenig"
# as reported by its DHCP request (firmware V01.16).
GRINDER_HOSTNAME_PREFIXES = (HOSTNAME_PREFIX, "mahlkoenig")


def is_grinder_hostname(hostname: str | None) -> bool:
    """True for network names a Mahlkönig grinder uses."""
    name = (hostname or "").strip().split(".", 1)[0].lower()
    return name.startswith(GRINDER_HOSTNAME_PREFIXES)


def serial_from_hostname(hostname: str | None) -> str | None:
    """Serial number from the grinder's network name, e.g. hemrohsg398E15 -> 398E15."""
    if not hostname:
        return None
    name = hostname.strip().split(".", 1)[0].lower()
    if not name.startswith(HOSTNAME_PREFIX) or len(name) == len(HOSTNAME_PREFIX):
        return None
    return normalize_serial(name[len(HOSTNAME_PREFIX) :])


def normalize_serial(serial: str | None) -> str | None:
    """Serial in one spelling, so the page and the network name give the same id."""
    return serial.strip().upper() if serial and serial.strip() else None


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


def format_fingerprint(digest: bytes) -> str:
    """Return a SHA-256 digest as colon separated hex (as browsers show it)."""
    return ":".join(f"{b:02X}" for b in digest)


def parse_fingerprint(value: str) -> bytes:
    """Inverse of :func:`format_fingerprint`."""
    digest = bytes.fromhex(value.replace(":", ""))
    if len(digest) != 32:
        raise ValueError("SHA-256 fingerprint must be 32 bytes")
    return digest


class E64Client:
    """Talk to one grinder."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        password: str | None,
        fingerprint: str | None = None,
    ) -> None:
        self._session = session
        self._host = host
        self._base = f"https://{host}"
        self._password = password or ""
        self._ssl: aiohttp.Fingerprint | bool = (
            aiohttp.Fingerprint(parse_fingerprint(fingerprint)) if fingerprint else False
        )
        self._lock = asyncio.Lock()
        self._logged_in = False

    @property
    def is_pinned(self) -> bool:
        """True when requests are restricted to a pinned certificate."""
        return isinstance(self._ssl, aiohttp.Fingerprint)

    async def async_fetch_fingerprint(self) -> str:
        """Connect once and return the SHA-256 fingerprint of the grinder's certificate.

        Uses a plain TLS connection instead of an HTTP request: aiohttp may
        release a small response's connection before its certificate can be read.
        """
        # No CA bundle is loaded, so creating the context does not block.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        writer = None
        try:
            async with asyncio.timeout(_TLS_TIMEOUT):
                _, writer = await asyncio.open_connection(self._host, 443, ssl=context)
            ssl_object = writer.get_extra_info("ssl_object")
            der = ssl_object.getpeercert(binary_form=True) if ssl_object else None
        except (OSError, ssl.SSLError, TimeoutError) as err:
            raise E64ConnectionError(f"TLS connection to {self._host}:443 failed: {err}") from err
        finally:
            if writer is not None:
                writer.close()
                with contextlib.suppress(OSError, ssl.SSLError):
                    await writer.wait_closed()
        if not der:
            raise E64ConnectionError("Grinder did not present a certificate")
        return format_fingerprint(hashlib.sha256(der).digest())

    async def _request(
        self, method: str, path: str, limit: int = _PAGE_LIMIT, **kwargs: Any
    ) -> tuple[int, bytes]:
        try:
            async with self._session.request(
                method,
                f"{self._base}{path}",
                ssl=self._ssl,
                timeout=_TIMEOUT,
                allow_redirects=False,
                **kwargs,
            ) as resp:
                if resp.content_length is not None and resp.content_length > limit:
                    raise E64ConnectionError(f"{path}: answer too large ({resp.content_length} B)")
                body = bytearray()
                async for chunk in resp.content.iter_chunked(65536):
                    body.extend(chunk)
                    if len(body) > limit:
                        raise E64ConnectionError(f"{path}: answer larger than {limit} B")
                return resp.status, bytes(body)
        except aiohttp.ServerFingerprintMismatch as err:
            raise E64CertificateError("Grinder certificate changed") from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise E64ConnectionError(f"{method} {path} failed: {err}") from err

    async def _session_valid(self) -> bool:
        _, body = await self._request("POST", "/rest_api/check_session", json={})
        return body.decode(errors="replace").strip() == _SESSION_VALID

    async def login(self) -> None:
        """Create a fresh authenticated session."""
        self._session.cookie_jar.clear()
        self._logged_in = False
        status, _ = await self._request("GET", "/login.php")
        if status >= 400:
            raise E64ConnectionError(f"login page returned HTTP {status}")
        if self._password:
            status, _ = await self._request(
                "POST", "/login.php", data={"password": self._password, "login": ""}
            )
            if status >= 500:
                raise E64ConnectionError(f"login returned HTTP {status}")
        if not await self._session_valid():
            raise E64AuthError("Grinder rejected the login")
        self._logged_in = True

    async def async_get_device_info(self) -> DeviceInfo:
        """Read serial, model and firmware from the service page."""
        async with self._lock:
            for attempt in range(2):
                if not self._logged_in:
                    await self.login()
                status, body = await self._request("GET", "/index.php")
                if status == 200:
                    return parse_device_info(body.decode(errors="replace"))
                self._logged_in = False
                if attempt == 1:
                    raise E64ConnectionError(f"service page returned HTTP {status}")
            raise E64ConnectionError("service page not available")  # pragma: no cover

    async def async_download_database(self) -> bytes:
        """Download the grinder database, logging in again when needed."""
        async with self._lock:
            for attempt in range(2):
                if not self._logged_in:
                    await self.login()
                status, body = await self._request(
                    "GET", "/rest_api/download_database", limit=MAX_DOWNLOAD_BYTES
                )
                if status == 200 and body.startswith(SQLITE_MAGIC):
                    return body
                # Expired session: the grinder answers 400 with JSON. Log in again.
                self._logged_in = False
                if attempt == 1:
                    raise E64ConnectionError(
                        f"database download failed (HTTP {status}, {len(body)} B)"
                    )
            raise E64ConnectionError("database download failed")  # pragma: no cover
