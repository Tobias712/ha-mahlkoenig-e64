"""Read-only client for the Mahlkönig Sync cloud (sync.mahlkoenig.com).

Optional addition to the local database download: the cloud knows the recipes
that the Mahlkönig Sync app manages and which recipe sits on which slot of the
grinder. This module only reads. Every request goes through ``_request``,
which refuses any path that is not in ``READ_PATHS`` (some read endpoints of
the cloud are POST queries, so the HTTP method alone does not tell).

Based on the cloud client of github.com/ressl/mahlkoenig-e64-ws
(MIT License, Copyright (c) 2026 Robert Ressl): endpoints, request bodies,
field names and the login flow. Full license text in THIRD_PARTY_NOTICES.md
next to this file. The cloud API is not documented by Mahlkönig and may change.

No Home Assistant imports, so the module can be tested on its own.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
import time
from typing import Any

import aiohttp

CLOUD_BASE_URL = "https://sync.mahlkoenig.com"

PATH_TOKEN = "/api/security-service/auth/token"  # noqa: S105 - a URL path, not a secret
PATH_MY_PROFILE = "/api/admin-service/profile/my-profile"
PATH_DEVICES = "/api/admin-service/device/query"
PATH_RECIPES = "/api/admin-service/cloud-recipe/query"
PATH_SLOTS = "/api/admin-service/cloud-recipe-slot/find-device-slots"

# Only these paths are ever requested. Write endpoints (cloud-recipe/create,
# cloud-recipe/merge, cloud-recipe-slot/put-many, ...) are deliberately missing.
READ_PATHS = frozenset({PATH_MY_PROFILE, PATH_DEVICES, PATH_RECIPES, PATH_SLOTS})

# Access tokens live about 10 minutes; log in again a little earlier.
TOKEN_TTL_S = 480
REQUEST_TIMEOUT_S = 25

_TOKEN_KEYS = ("access_token", "accessToken", "token", "id_token", "jwt")


class CloudError(Exception):
    """Cloud not reachable or unexpected answer."""


class CloudAuthError(CloudError):
    """Login rejected."""


class CloudDeviceNotFound(CloudError):
    """The account has no E64 grinder."""


def _g(value: Any) -> float | None:
    """Milligrams -> grams."""
    return round(value / 1000, 1) if isinstance(value, int | float) else None


def _s(value: Any) -> float | None:
    """Milliseconds -> seconds."""
    return round(value / 1000, 1) if isinstance(value, int | float) else None


def _num(value: Any) -> float | int | None:
    return value if isinstance(value, int | float) and not isinstance(value, bool) else None


def _str(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


@dataclass(frozen=True, slots=True)
class CloudRecipe:
    """One recipe as stored in the cloud (units converted)."""

    recipe_id: int
    name: str | None
    bean: str | None = None
    mode: str | None = None
    recipe_type: str | None = None
    dose_g: float | None = None
    grind_time_s: float | None = None
    coarseness: float | int | None = None
    yield_g: float | None = None
    brew_time_s: float | None = None
    brew_ratio: float | int | None = None


@dataclass(frozen=True, slots=True)
class CloudSlot:
    """A grinder slot and the cloud recipe assigned to it."""

    slot: int
    recipe: CloudRecipe | None


@dataclass(slots=True)
class CloudSnapshot:
    """Everything one cloud refresh returns."""

    device_id: str
    device_name: str | None
    slots: list[CloudSlot] = field(default_factory=list)
    recipes: list[CloudRecipe] = field(default_factory=list)
    # Field names (never values) of the raw answers, for diagnostics: the
    # cloud API is undocumented, so this shows what an account really returns.
    raw_keys: dict[str, list[str]] = field(default_factory=dict)


def parse_recipe(raw: Any) -> CloudRecipe | None:
    """Convert one cloud recipe; None if it has no id."""
    if not isinstance(raw, Mapping):
        return None
    recipe_id = raw.get("cloudRecipeId")
    if not isinstance(recipe_id, int) or isinstance(recipe_id, bool):
        return None
    return CloudRecipe(
        recipe_id=recipe_id,
        name=_str(raw.get("name")),
        bean=_str(raw.get("bean")),
        mode=_str(raw.get("mode")),
        recipe_type=_str(raw.get("type")),
        dose_g=_g(raw.get("grindWeight")),
        grind_time_s=_s(raw.get("grindTime")),
        coarseness=_num(raw.get("coarseness")),
        yield_g=_g(raw.get("brewWeight")),
        brew_time_s=_s(raw.get("brewTime")),
        brew_ratio=_num(raw.get("brewRatio")),
    )


def parse_slots(raw_slots: Iterable[Any], recipes: Iterable[CloudRecipe]) -> list[CloudSlot]:
    """Slot assignments, sorted by slot number.

    A slot carries a (possibly partial) recipe object; the full recipe from the
    recipe list wins when the id matches.
    """
    by_id = {r.recipe_id: r for r in recipes}
    slots: dict[int, CloudSlot] = {}
    for raw in raw_slots:
        if not isinstance(raw, Mapping):
            continue
        number = raw.get("slot")
        if not isinstance(number, int) or isinstance(number, bool):
            continue
        embedded = parse_recipe(raw.get("recipe"))
        recipe = by_id.get(embedded.recipe_id, embedded) if embedded else None
        slots[number] = CloudSlot(slot=number, recipe=recipe)
    return [slots[n] for n in sorted(slots)]


def _norm_serial(value: Any) -> str:
    return "".join(ch for ch in str(value or "") if ch.isalnum()).upper()


def pick_device(devices: Iterable[Any], serial: str | None) -> Mapping[str, Any] | None:
    """The grinder in the account: by serial number, else the only E64."""
    grinders = [
        d
        for d in devices
        if isinstance(d, Mapping)
        and d.get("deviceId") is not None
        and "E64" in str(d.get("type") or "").upper()
    ]
    wanted = _norm_serial(serial)
    if wanted:
        for dev in grinders:
            if _norm_serial(dev.get("serial")) == wanted:
                return dev
    return grinders[0] if len(grinders) == 1 else None


def _items(data: Any) -> list[Any]:
    """List answers come either bare or as {"items": [...]}."""
    if isinstance(data, list):
        return data
    if isinstance(data, Mapping) and isinstance(data.get("items"), list):
        return data["items"]
    return []


def _keys(items: list[Any]) -> list[str]:
    return sorted({k for item in items if isinstance(item, Mapping) for k in item})


class SyncCloudClient:
    """Read-only access to the Mahlkönig Sync cloud."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        *,
        base_url: str = CLOUD_BASE_URL,
    ) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._base_url = base_url.rstrip("/")
        self._token: str | None = None
        self._token_time = 0.0
        self._company_id: int | None = None
        self.device_id: str | None = None
        self.device_name: str | None = None

    async def async_login(self) -> None:
        """Get a fresh access token."""
        payload = {
            "username": self._username,
            "password": self._password,
            "grant_type": "password",
        }
        try:
            async with self._session.post(
                f"{self._base_url}{PATH_TOKEN}",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_S),
            ) as resp:
                if resp.status in (400, 401, 403):
                    raise CloudAuthError(f"Cloud login rejected (HTTP {resp.status})")
                if resp.status >= 400:
                    raise CloudError(f"Cloud login failed (HTTP {resp.status})")
                data = await resp.json(content_type=None)
        except CloudError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise CloudError(f"Cloud login failed: {err}") from err
        token = None
        if isinstance(data, Mapping):
            token = next((_str(data.get(k)) for k in _TOKEN_KEYS if _str(data.get(k))), None)
        if not token:
            raise CloudAuthError("Cloud login answer contains no access token")
        self._token = token
        self._token_time = time.monotonic()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        params: Mapping[str, Any] | None = None,
        retry: bool = True,
    ) -> Any:
        if path not in READ_PATHS:
            raise CloudError(f"Refusing to request {path}: not a known read endpoint")
        if not self._token or time.monotonic() - self._token_time >= TOKEN_TTL_S:
            await self.async_login()
        try:
            async with self._session.request(
                method,
                f"{self._base_url}{path}",
                json=json_body,
                params=params,
                headers={"Authorization": f"Bearer {self._token}", "Accept": "application/json"},
                timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_S),
            ) as resp:
                if resp.status == 401 and retry:
                    self._token = None
                    return await self._request(
                        method, path, json_body=json_body, params=params, retry=False
                    )
                if resp.status == 401:
                    raise CloudAuthError(f"Cloud rejected the token on {path}")
                if resp.status == 204:
                    return None
                if resp.status >= 400:
                    raise CloudError(f"Cloud answered HTTP {resp.status} on {path}")
                text = await resp.text()
                if not text.strip():
                    return None
                return await resp.json(content_type=None)
        except CloudError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise CloudError(f"Cloud request {path} failed: {err}") from err

    async def _async_company_id(self) -> int | None:
        if self._company_id is None:
            try:
                profile = await self._request("GET", PATH_MY_PROFILE)
            except CloudAuthError:
                raise
            except CloudError:
                return None  # home accounts may not have a profile; devices still work
            company = profile.get("company") if isinstance(profile, Mapping) else None
            cid = company.get("companyId") if isinstance(company, Mapping) else None
            self._company_id = cid if isinstance(cid, int) else None
        return self._company_id

    async def async_find_device(self, serial: str | None) -> None:
        """Find the grinder in the account (sets ``device_id``)."""
        body: dict[str, Any] = {"pager": {"firstResult": 0, "pageSize": 50}}
        company_id = await self._async_company_id()
        if company_id is not None:
            body["companyId"] = company_id
        devices = _items(await self._request("POST", PATH_DEVICES, json_body=body))
        device = pick_device(devices, serial)
        if device is None:
            raise CloudDeviceNotFound(
                f"No matching E64 grinder in the cloud account ({len(devices)} devices)"
            )
        self.device_id = str(device["deviceId"])
        self.device_name = _str(device.get("name"))

    async def async_fetch(self, serial: str | None) -> CloudSnapshot:
        """Recipes and slot assignments of the grinder."""
        if self.device_id is None:
            await self.async_find_device(serial)
        assert self.device_id is not None
        body: dict[str, Any] = {
            "pager": {"firstResult": 0, "pageSize": 100},
            "orderBy": "name",
            "orderDir": "ASC",
        }
        company_id = await self._async_company_id()
        if company_id is not None:
            body["companyId"] = company_id
        raw_recipes = _items(await self._request("POST", PATH_RECIPES, json_body=body))
        raw_slots = _items(
            await self._request("GET", PATH_SLOTS, params={"deviceId": self.device_id})
        )
        recipes = [r for r in (parse_recipe(x) for x in raw_recipes) if r]
        return CloudSnapshot(
            device_id=self.device_id,
            device_name=self.device_name,
            slots=parse_slots(raw_slots, recipes),
            recipes=recipes,
            raw_keys={
                "recipe": _keys(raw_recipes),
                "slot": _keys(raw_slots),
                "slot.recipe": _keys(
                    [s.get("recipe") for s in raw_slots if isinstance(s, Mapping)]
                ),
            },
        )
