"""Tests for the read-only cloud client (synthetic answers, no network)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from e64local.cloud import (
    PATH_DEVICES,
    PATH_MY_PROFILE,
    PATH_RECIPES,
    PATH_SLOTS,
    PATH_TOKEN,
    READ_PATHS,
    CloudAuthError,
    CloudDeviceNotFound,
    CloudError,
    SyncCloudClient,
    parse_recipe,
    parse_slots,
    pick_device,
)

RECIPE = {
    "cloudRecipeId": 7,
    "name": "Hausmischung",
    "bean": "Yocomo",
    "mode": "GBW",
    "type": "Double",
    "grindWeight": 18000,
    "grindTime": 6500,
    "coarseness": 230,
    "brewWeight": 40000,
    "brewTime": 28000,
    "brewRatio": 2.2,
}


class FakeResponse:
    def __init__(self, status: int, body: Any) -> None:
        self.status = status
        self._text = "" if body is None else json.dumps(body)

    async def __aenter__(self) -> FakeResponse:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def text(self) -> str:
        return self._text

    async def json(self, content_type: str | None = None) -> Any:
        return json.loads(self._text)


class FakeSession:
    """Answers by path; records every request."""

    def __init__(self, answers: dict[str, list[tuple[int, Any]]]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, str, Any]] = []

    def _answer(self, method: str, url: str, body: Any) -> FakeResponse:
        path = url.removeprefix("https://sync.mahlkoenig.com")
        self.calls.append((method, path, body))
        queue = self.answers[path]
        status, data = queue.pop(0) if len(queue) > 1 else queue[0]
        return FakeResponse(status, data)

    def post(self, url: str, json: Any = None, **_: Any) -> FakeResponse:
        return self._answer("POST", url, json)

    def request(self, method: str, url: str, json: Any = None, **_: Any) -> FakeResponse:
        return self._answer(method, url, json)


def _answers(**override: list[tuple[int, Any]]) -> dict[str, list[tuple[int, Any]]]:
    answers = {
        PATH_TOKEN: [(200, {"access_token": "t1"})],
        PATH_MY_PROFILE: [(200, {"company": {"companyId": 42}})],
        PATH_DEVICES: [
            (
                200,
                {
                    "items": [
                        {"deviceId": "s1", "type": "SYNC_SCALE", "serial": "X"},
                        {"deviceId": "g1", "type": "E64WS", "serial": "123ABC", "name": "Mühle"},
                    ]
                },
            )
        ],
        PATH_RECIPES: [(200, {"items": [RECIPE]})],
        PATH_SLOTS: [(200, [{"slot": 2, "recipe": {"cloudRecipeId": 7}}, {"slot": 1}])],
    }
    answers.update(override)
    return answers


def test_parse_recipe_converts_units() -> None:
    recipe = parse_recipe(RECIPE)
    assert recipe is not None
    assert recipe.dose_g == 18.0
    assert recipe.yield_g == 40.0
    assert recipe.brew_time_s == 28.0
    assert recipe.grind_time_s == 6.5
    assert recipe.coarseness == 230
    assert recipe.recipe_type == "Double"


@pytest.mark.parametrize("raw", [None, {}, {"cloudRecipeId": "7"}, {"cloudRecipeId": True}])
def test_parse_recipe_needs_int_id(raw: Any) -> None:
    assert parse_recipe(raw) is None


def test_parse_slots_prefers_full_recipe_and_sorts() -> None:
    full = parse_recipe(RECIPE)
    slots = parse_slots(
        [{"slot": 3, "recipe": {"cloudRecipeId": 7}}, {"slot": 1}, {"slot": "x"}, None],
        [full],
    )
    assert [s.slot for s in slots] == [1, 3]
    assert slots[0].recipe is None
    assert slots[1].recipe == full


def test_parse_slots_keeps_unknown_embedded_recipe() -> None:
    slots = parse_slots([{"slot": 1, "recipe": {"cloudRecipeId": 9, "name": "Neu"}}], [])
    assert slots[0].recipe is not None
    assert slots[0].recipe.name == "Neu"


def test_pick_device_by_serial_or_single_grinder() -> None:
    devices = [
        {"deviceId": "s1", "type": "SYNC_SCALE", "serial": "A"},
        {"deviceId": "g1", "type": "E64WS", "serial": "HSG-123ABC"},
        {"deviceId": "g2", "type": "E64WS", "serial": "111111"},
    ]
    assert pick_device(devices, "hsg 123abc")["deviceId"] == "g1"
    # two grinders and no matching serial: ambiguous
    assert pick_device(devices, None) is None
    assert pick_device(devices[:2], None)["deviceId"] == "g1"
    assert pick_device(devices[:1], None) is None


def test_read_paths_contain_no_write_endpoint() -> None:
    for path in READ_PATHS:
        assert not any(word in path for word in ("create", "merge", "put", "update", "delete"))


def test_fetch_reads_slots_and_recipes() -> None:
    session = FakeSession(_answers())
    client = SyncCloudClient(session, "user@example.com", "pw")
    snapshot = asyncio.run(client.async_fetch("123ABC"))
    assert snapshot.device_id == "g1"
    assert snapshot.device_name == "Mühle"
    assert [s.slot for s in snapshot.slots] == [1, 2]
    assert snapshot.slots[1].recipe is not None
    assert snapshot.slots[1].recipe.name == "Hausmischung"
    assert "cloudRecipeId" in snapshot.raw_keys["recipe"]
    devices_call = next(c for c in session.calls if c[1] == PATH_DEVICES)
    assert devices_call[2]["companyId"] == 42
    # only one login for the whole refresh
    assert sum(1 for c in session.calls if c[1] == PATH_TOKEN) == 1


def test_fetch_without_profile_still_works() -> None:
    session = FakeSession(_answers(**{PATH_MY_PROFILE: [(404, None)]}))
    snapshot = asyncio.run(SyncCloudClient(session, "u", "p").async_fetch("123ABC"))
    assert snapshot.device_id == "g1"
    devices_call = next(c for c in session.calls if c[1] == PATH_DEVICES)
    assert "companyId" not in devices_call[2]


def test_login_rejected() -> None:
    session = FakeSession(_answers(**{PATH_TOKEN: [(401, {"error": "invalid_grant"})]}))
    with pytest.raises(CloudAuthError):
        asyncio.run(SyncCloudClient(session, "u", "bad").async_fetch(None))


def test_login_without_token_is_auth_error() -> None:
    session = FakeSession(_answers(**{PATH_TOKEN: [(200, {"expires_in": 600})]}))
    with pytest.raises(CloudAuthError):
        asyncio.run(SyncCloudClient(session, "u", "p").async_fetch(None))


def test_expired_token_logs_in_again_once() -> None:
    session = FakeSession(_answers(**{PATH_RECIPES: [(401, None), (200, {"items": [RECIPE]})]}))
    snapshot = asyncio.run(SyncCloudClient(session, "u", "p").async_fetch("123ABC"))
    assert len(snapshot.recipes) == 1
    assert sum(1 for c in session.calls if c[1] == PATH_TOKEN) == 2


def test_no_grinder_in_account() -> None:
    session = FakeSession(_answers(**{PATH_DEVICES: [(200, {"items": []})]}))
    with pytest.raises(CloudDeviceNotFound):
        asyncio.run(SyncCloudClient(session, "u", "p").async_fetch("123ABC"))


def test_server_error_is_cloud_error() -> None:
    session = FakeSession(_answers(**{PATH_SLOTS: [(500, None)]}))
    with pytest.raises(CloudError):
        asyncio.run(SyncCloudClient(session, "u", "p").async_fetch("123ABC"))


def test_refuses_paths_outside_allowlist() -> None:
    client = SyncCloudClient(FakeSession(_answers()), "u", "p")
    with pytest.raises(CloudError, match="Refusing"):
        asyncio.run(client._request("POST", "/api/admin-service/cloud-recipe/create"))
