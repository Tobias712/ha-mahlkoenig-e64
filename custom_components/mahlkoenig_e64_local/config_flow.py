"""Config flow for the Mahlkönig E64 WS (local) integration."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir, selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .api import (
    DeviceInfo,
    E64AuthError,
    E64CertificateError,
    E64Client,
    E64Error,
    is_grinder_hostname,
    normalize_serial,
    serial_from_hostname,
)
from .cloud import CloudAuthError, CloudDeviceNotFound, CloudError, SyncCloudClient
from .const import (
    CONF_CERT_FINGERPRINT,
    CONF_CLOUD_PASSWORD,
    CONF_CLOUD_USERNAME,
    CONF_CONDITION_ENTITY,
    CONF_GBS_ENABLED,
    CONF_GBS_MACHINE_ENTITY,
    CONF_GBS_PORT,
    CONF_GBS_TIMER_ENTITY,
    CONF_GBS_WEIGHT_ENTITY,
    CONF_KNOWN_SEGMENTS,
    CONF_MAC,
    CONF_MAX_OUT_PERCENT,
    CONF_MIN_DURATION,
    CONF_MIN_OUT,
    CONF_MIN_SHOT_TIME,
    CONF_MOTION_ENTITY,
    CONF_POWER_ENTITY,
    CONF_POWER_THRESHOLD,
    CONF_SAFETY_INTERVAL,
    CONF_SCAN_INTERVAL,
    CONF_SEGMENT_NAMES,
    CONF_TRIGGER_MODE,
    DEFAULT_GBS_PORT,
    DEFAULT_MACHINE_MIN_DURATION,
    DEFAULT_MACHINE_THRESHOLD,
    DEFAULT_MAX_OUT_PERCENT,
    DEFAULT_MIN_DURATION,
    DEFAULT_MIN_OUT,
    DEFAULT_MIN_SHOT_TIME,
    DEFAULT_POWER_THRESHOLD,
    DEFAULT_SAFETY_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    GBS_OPTION_KEYS,
    ISSUE_CERT_CHANGED,
    ISSUE_CLOUD_AUTH,
    MAX_SAFETY_INTERVAL,
    MAX_SCAN_INTERVAL,
    MIN_SAFETY_INTERVAL,
    MIN_SCAN_INTERVAL,
    TRIGGER_INTERVAL,
    TRIGGER_MACHINE,
    TRIGGER_MODES,
    TRIGGER_MOTION,
    TRIGGER_POWER,
)
from .coordinator import E64ConfigEntry
from .parser import type_label

_LOGGER = logging.getLogger(__name__)

_PASSWORD_SELECTOR = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)


async def _connect(
    hass: HomeAssistant, host: str, password: str | None, fingerprint: str | None
) -> tuple[DeviceInfo, str]:
    """Pin the certificate (if not given), log in and read the device info."""
    from . import create_session

    session = create_session(hass)
    try:
        if fingerprint is None:
            fingerprint = await E64Client(session, host, None).async_fetch_fingerprint()
        client = E64Client(session, host, password, fingerprint)
        await client.login()
        return await client.async_get_device_info(), fingerprint
    finally:
        await session.close()


def _errors_for(err: Exception) -> dict[str, str]:
    if isinstance(err, E64AuthError):
        return {"base": "invalid_auth"}
    if isinstance(err, E64CertificateError):
        return {"base": "certificate_changed"}
    if isinstance(err, E64Error):
        _LOGGER.warning("Connection to the grinder failed: %s", err)
        return {"base": "cannot_connect"}
    _LOGGER.exception("Unexpected error", exc_info=err)
    return {"base": "unknown"}


# --------------------------------------------------------------------------
# Trigger option schemas, shared by the config and the options flow
# --------------------------------------------------------------------------
def _trigger_mode_schema(current: str) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_TRIGGER_MODE, default=current): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=list(TRIGGER_MODES),
                    translation_key=CONF_TRIGGER_MODE,
                    mode=selector.SelectSelectorMode.LIST,
                )
            )
        }
    )


def _safety_field(current: Mapping[str, Any]) -> dict[Any, Any]:
    return {
        vol.Required(
            CONF_SAFETY_INTERVAL,
            default=current.get(CONF_SAFETY_INTERVAL, DEFAULT_SAFETY_INTERVAL),
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=MIN_SAFETY_INTERVAL,
                max=MAX_SAFETY_INTERVAL,
                step=1,
                unit_of_measurement="h",
                mode=selector.NumberSelectorMode.BOX,
            )
        )
    }


CONDITION_DOMAINS = ["binary_sensor", "light", "switch", "input_boolean"]


def _condition_field(current: Mapping[str, Any]) -> dict[Any, Any]:
    entity = current.get(CONF_CONDITION_ENTITY)
    return {
        vol.Optional(
            CONF_CONDITION_ENTITY, **({"default": entity} if entity else {})
        ): selector.EntitySelector(selector.EntitySelectorConfig(domain=CONDITION_DOMAINS))
    }


def _power_schema(current: Mapping[str, Any], mode: str) -> vol.Schema:
    """Grinder plug (mode power) or espresso machine plug (mode machine)."""
    machine = mode == TRIGGER_MACHINE
    same_mode = current.get(CONF_TRIGGER_MODE) == mode
    threshold = current.get(CONF_POWER_THRESHOLD) if same_mode else None
    duration = current.get(CONF_MIN_DURATION) if same_mode else None
    entity = current.get(CONF_POWER_ENTITY) if same_mode else None
    return vol.Schema(
        {
            vol.Required(
                CONF_POWER_ENTITY, **({"default": entity} if entity else {})
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor", device_class="power")
            ),
            vol.Required(
                CONF_POWER_THRESHOLD,
                default=threshold
                if threshold is not None
                else (DEFAULT_MACHINE_THRESHOLD if machine else DEFAULT_POWER_THRESHOLD),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=5,
                    max=3000,
                    step=5,
                    unit_of_measurement="W",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_MIN_DURATION,
                default=duration
                if duration is not None
                else (DEFAULT_MACHINE_MIN_DURATION if machine else DEFAULT_MIN_DURATION),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=600,
                    step=5,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            **_condition_field(current if same_mode else {}),
            **_safety_field(current),
        }
    )


def _motion_schema(current: Mapping[str, Any]) -> vol.Schema:
    same_mode = current.get(CONF_TRIGGER_MODE) == TRIGGER_MOTION
    entity = current.get(CONF_MOTION_ENTITY)
    return vol.Schema(
        {
            vol.Required(
                CONF_MOTION_ENTITY, **({"default": entity} if entity else {})
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="binary_sensor",
                    device_class=["motion", "occupancy", "presence"],
                )
            ),
            **_condition_field(current if same_mode else {}),
            **_safety_field(current),
        }
    )


def _interval_schema(current: Mapping[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=current.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=MAX_SCAN_INTERVAL,
                    step=60,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            )
        }
    )


def _clean_options(mode: str, user_input: Mapping[str, Any]) -> dict[str, Any]:
    """Keep only the options that belong to the chosen mode, with proper types."""
    options: dict[str, Any] = {CONF_TRIGGER_MODE: mode}
    if mode in (TRIGGER_POWER, TRIGGER_MACHINE):
        options[CONF_POWER_ENTITY] = user_input[CONF_POWER_ENTITY]
        options[CONF_POWER_THRESHOLD] = float(user_input[CONF_POWER_THRESHOLD])
        options[CONF_MIN_DURATION] = int(user_input[CONF_MIN_DURATION])
    elif mode == TRIGGER_MOTION:
        options[CONF_MOTION_ENTITY] = user_input[CONF_MOTION_ENTITY]
    else:
        options[CONF_SCAN_INTERVAL] = int(user_input[CONF_SCAN_INTERVAL])
    if mode != TRIGGER_INTERVAL:
        options[CONF_SAFETY_INTERVAL] = int(user_input[CONF_SAFETY_INTERVAL])
        if condition := user_input.get(CONF_CONDITION_ENTITY):
            options[CONF_CONDITION_ENTITY] = condition
    return options


class _TriggerSteps:
    """Trigger steps shared by config and options flow.

    Subclasses implement ``_finish_triggers`` and provide ``_current_options``.
    """

    _current_options: Mapping[str, Any]
    _mode: str

    async def async_step_trigger(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Explain the risk and let the user choose how downloads are triggered."""
        if user_input is not None:
            self._mode = user_input[CONF_TRIGGER_MODE]
            return await getattr(self, f"async_step_{self._mode}")()
        return self.async_show_form(  # type: ignore[attr-defined]
            step_id="trigger",
            data_schema=_trigger_mode_schema(
                self._current_options.get(CONF_TRIGGER_MODE, TRIGGER_POWER)
            ),
        )

    async def async_step_power(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Smart plug with power measurement."""
        if user_input is not None:
            return await self._finish_triggers(_clean_options(TRIGGER_POWER, user_input))
        return self.async_show_form(  # type: ignore[attr-defined]
            step_id="power", data_schema=_power_schema(self._current_options, TRIGGER_POWER)
        )

    async def async_step_machine(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Espresso machine with power measurement."""
        if user_input is not None:
            return await self._finish_triggers(_clean_options(TRIGGER_MACHINE, user_input))
        return self.async_show_form(  # type: ignore[attr-defined]
            step_id="machine",
            data_schema=_power_schema(self._current_options, TRIGGER_MACHINE),
        )

    async def async_step_motion(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Motion sensor in the room."""
        if user_input is not None:
            return await self._finish_triggers(_clean_options(TRIGGER_MOTION, user_input))
        return self.async_show_form(  # type: ignore[attr-defined]
            step_id="motion", data_schema=_motion_schema(self._current_options)
        )

    async def async_step_interval(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Fixed interval (not recommended)."""
        if user_input is not None:
            return await self._finish_triggers(_clean_options(TRIGGER_INTERVAL, user_input))
        return self.async_show_form(  # type: ignore[attr-defined]
            step_id="interval", data_schema=_interval_schema(self._current_options)
        )

    async def _finish_triggers(self, options: dict[str, Any]) -> ConfigFlowResult:
        raise NotImplementedError


class E64ConfigFlow(_TriggerSteps, ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._discovered: dict[str, str] = {}
        self._title = ""
        self._current_options: Mapping[str, Any] = {}
        self._mode = TRIGGER_POWER

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for host and (optional) owner password."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            password = user_input.get(CONF_PASSWORD) or None
            try:
                info, fingerprint = await _connect(self.hass, host, password, None)
            except Exception as err:  # noqa: BLE001
                errors = _errors_for(err)
            else:
                await self.async_set_unique_id(normalize_serial(info.serial) or host)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                self._data = {
                    CONF_HOST: host,
                    CONF_PASSWORD: password,
                    CONF_CERT_FINGERPRINT: fingerprint,
                }
                self._title = f"{info.model or 'E64'} {info.serial or host}".strip()
                return await self.async_step_trigger()

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Optional(CONF_PASSWORD): _PASSWORD_SELECTOR,
            }
        )
        return self.async_show_form(
            step_id="user",
            # Keep the host after an error, never pre-fill the password.
            data_schema=self.add_suggested_values_to_schema(
                schema, {CONF_HOST: user_input[CONF_HOST]} if user_input else None
            ),
            errors=errors,
        )

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """Grinder found on the network by its name (hemrohsg<serial> or Mahlkoenig)."""
        if not is_grinder_hostname(discovery_info.hostname):
            return self.async_abort(reason="not_supported")
        host = discovery_info.ip
        mac = format_mac(discovery_info.macaddress)
        serial = serial_from_hostname(discovery_info.hostname)
        # Already set up: follow a changed IP address, remember the MAC, then stop.
        for entry in self._async_current_entries(include_ignore=False):
            if (
                entry.data.get(CONF_MAC) == mac
                or (serial and entry.unique_id == serial)
                or entry.data.get(CONF_HOST) == host
            ):
                updates = {CONF_HOST: host, CONF_MAC: mac}
                if any(entry.data.get(k) != v for k, v in updates.items()):
                    return self.async_update_reload_and_abort(
                        entry, data_updates=updates, reason="already_configured"
                    )
                return self.async_abort(reason="already_configured")
        # Without a serial in the name the MAC keeps parallel discoveries apart;
        # the serial from the service page replaces it after login.
        await self.async_set_unique_id(serial or f"mac_{mac}")
        self._abort_if_unique_id_configured()
        name = f"E64 WS {serial}" if serial else (discovery_info.hostname or host)
        self._discovered = {CONF_HOST: host, CONF_MAC: mac, "serial": serial or "", "name": name}
        self.context["title_placeholders"] = {"name": name}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm the discovered grinder and ask for the owner password."""
        host = self._discovered[CONF_HOST]
        mac = self._discovered[CONF_MAC]
        errors: dict[str, str] = {}
        if user_input is not None:
            password = user_input.get(CONF_PASSWORD) or None
            try:
                info, fingerprint = await _connect(self.hass, host, password, None)
            except Exception as err:  # noqa: BLE001
                errors = _errors_for(err)
            else:
                serial = normalize_serial(info.serial)
                expected = self._discovered["serial"]
                if expected and serial and serial != expected:
                    return self.async_abort(reason="wrong_device")
                await self.async_set_unique_id(serial or f"mac_{mac}", raise_on_progress=False)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host, CONF_MAC: mac})
                self._data = {
                    CONF_HOST: host,
                    CONF_MAC: mac,
                    CONF_PASSWORD: password,
                    CONF_CERT_FINGERPRINT: fingerprint,
                }
                self._title = f"{info.model or 'E64'} {serial or host}".strip()
                return await self.async_step_trigger()
        return self.async_show_form(
            step_id="discovery_confirm",
            data_schema=vol.Schema({vol.Optional(CONF_PASSWORD): _PASSWORD_SELECTOR}),
            description_placeholders={"name": self._discovered["name"], "host": host},
            errors=errors,
        )

    async def _finish_triggers(self, options: dict[str, Any]) -> ConfigFlowResult:
        return self.async_create_entry(title=self._title, data=self._data, options=options)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start re-authentication."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the new password."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            password = user_input.get(CONF_PASSWORD) or None
            try:
                await _connect(
                    self.hass,
                    entry.data[CONF_HOST],
                    password,
                    entry.data.get(CONF_CERT_FINGERPRINT),
                )
            except Exception as err:  # noqa: BLE001
                errors = _errors_for(err)
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: password}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Optional(CONF_PASSWORD): _PASSWORD_SELECTOR}),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change host/password and pin the grinder's current certificate again."""
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            password = user_input.get(CONF_PASSWORD) or None
            try:
                info, fingerprint = await _connect(self.hass, host, password, None)
            except Exception as err:  # noqa: BLE001
                errors = _errors_for(err)
            else:
                await self.async_set_unique_id(normalize_serial(info.serial) or host)
                self._abort_if_unique_id_mismatch(reason="wrong_device")
                ir.async_delete_issue(self.hass, DOMAIN, f"{ISSUE_CERT_CHANGED}_{entry.entry_id}")
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_HOST: host,
                        CONF_PASSWORD: password,
                        CONF_CERT_FINGERPRINT: fingerprint,
                    },
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Optional(CONF_PASSWORD): _PASSWORD_SELECTOR,
            }
        )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                schema, {CONF_HOST: entry.data[CONF_HOST]}
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: E64ConfigEntry) -> E64OptionsFlow:
        """Return the options flow."""
        return E64OptionsFlow()


class E64OptionsFlow(_TriggerSteps, OptionsFlowWithReload):
    """Change how downloads are triggered and name the recipes."""

    _mode = TRIGGER_POWER

    @property
    def _current_options(self) -> Mapping[str, Any]:  # type: ignore[override]
        return self.config_entry.options

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose what to change."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["trigger", "recipe_names", "shot_filter", "gbs", "cloud"],
        )

    async def async_step_gbs(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Grind-by-Sync with a scale in Home Assistant (e.g. Acaia)."""
        options = self.config_entry.options
        errors: dict[str, str] = {}
        if user_input is not None:
            enabled = bool(user_input.get(CONF_GBS_ENABLED))
            weight = user_input.get(CONF_GBS_WEIGHT_ENTITY)
            if enabled and not weight:
                errors[CONF_GBS_WEIGHT_ENTITY] = "gbs_weight_missing"
            else:
                new = {k: v for k, v in options.items() if k not in GBS_OPTION_KEYS}
                new[CONF_GBS_ENABLED] = enabled
                if weight:
                    new[CONF_GBS_WEIGHT_ENTITY] = weight
                if user_input.get(CONF_GBS_TIMER_ENTITY):
                    new[CONF_GBS_TIMER_ENTITY] = user_input[CONF_GBS_TIMER_ENTITY]
                if user_input.get(CONF_GBS_MACHINE_ENTITY):
                    new[CONF_GBS_MACHINE_ENTITY] = user_input[CONF_GBS_MACHINE_ENTITY]
                new[CONF_GBS_PORT] = int(user_input.get(CONF_GBS_PORT, DEFAULT_GBS_PORT))
                return self.async_create_entry(data=new)

        schema = vol.Schema(
            {
                vol.Required(CONF_GBS_ENABLED, default=False): selector.BooleanSelector(),
                vol.Optional(CONF_GBS_WEIGHT_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", device_class="weight")
                ),
                vol.Optional(CONF_GBS_TIMER_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="binary_sensor")
                ),
                vol.Optional(CONF_GBS_MACHINE_ENTITY): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain=["switch", "binary_sensor", "input_boolean"]
                    )
                ),
                vol.Required(CONF_GBS_PORT, default=DEFAULT_GBS_PORT): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1, max=65535, step=1, mode=selector.NumberSelectorMode.BOX
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="gbs",
            data_schema=self.add_suggested_values_to_schema(schema, dict(options)),
            errors=errors,
        )

    async def async_step_cloud(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Optional, read-only access to the Mahlkönig Sync cloud.

        An empty e-mail address switches the cloud off again. The password
        field may stay empty to keep the stored password for the same account.
        """
        data = self.config_entry.data
        errors: dict[str, str] = {}
        if user_input is not None:
            username = (user_input.get(CONF_CLOUD_USERNAME) or "").strip()
            password = user_input.get(CONF_CLOUD_PASSWORD) or ""
            if username and not password and username == data.get(CONF_CLOUD_USERNAME):
                password = data.get(CONF_CLOUD_PASSWORD) or ""
            new_data = {
                k: v for k, v in data.items() if k not in (CONF_CLOUD_USERNAME, CONF_CLOUD_PASSWORD)
            }
            if username and not password:
                errors["base"] = "cloud_password_missing"
            elif username:
                runtime = getattr(self.config_entry, "runtime_data", None)
                serial = runtime.coordinator.device_info.serial if runtime else None
                client = SyncCloudClient(async_get_clientsession(self.hass), username, password)
                try:
                    await client.async_find_device(serial)
                except CloudAuthError:
                    errors["base"] = "cloud_invalid_auth"
                except CloudDeviceNotFound:
                    errors["base"] = "cloud_no_device"
                except CloudError as err:
                    _LOGGER.warning("Mahlkönig cloud not reachable: %s", err)
                    errors["base"] = "cloud_cannot_connect"
                else:
                    new_data[CONF_CLOUD_USERNAME] = username
                    new_data[CONF_CLOUD_PASSWORD] = password
            if not errors:
                self.hass.config_entries.async_update_entry(self.config_entry, data=new_data)
                ir.async_delete_issue(
                    self.hass, DOMAIN, f"{ISSUE_CLOUD_AUTH}_{self.config_entry.entry_id}"
                )
                # Options stay the same, so reload explicitly to apply the new data.
                self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
                return self.async_create_entry(data=dict(self.config_entry.options))

        schema = vol.Schema(
            {
                vol.Optional(CONF_CLOUD_USERNAME): selector.TextSelector(
                    selector.TextSelectorConfig(
                        type=selector.TextSelectorType.EMAIL, autocomplete="username"
                    )
                ),
                vol.Optional(CONF_CLOUD_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(
                        type=selector.TextSelectorType.PASSWORD, autocomplete="current-password"
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="cloud",
            data_schema=self.add_suggested_values_to_schema(
                schema, {CONF_CLOUD_USERNAME: data.get(CONF_CLOUD_USERNAME, "")}
            ),
            errors=errors,
        )

    async def _finish_triggers(self, options: dict[str, Any]) -> ConfigFlowResult:
        # Keep recipe names and known segments when only the trigger changes.
        keep = {
            k: self.config_entry.options[k]
            for k in (
                CONF_SEGMENT_NAMES,
                CONF_KNOWN_SEGMENTS,
                CONF_MIN_OUT,
                CONF_MIN_SHOT_TIME,
                CONF_MAX_OUT_PERCENT,
                *GBS_OPTION_KEYS,
            )
            if k in self.config_entry.options
        }
        return self.async_create_entry(data={**options, **keep})

    async def async_step_shot_filter(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Thresholds for plausible shots in the long-term statistics."""
        options = self.config_entry.options
        if user_input is not None:
            return self.async_create_entry(
                data={
                    **options,
                    CONF_MIN_OUT: float(user_input[CONF_MIN_OUT]),
                    CONF_MIN_SHOT_TIME: float(user_input[CONF_MIN_SHOT_TIME]),
                    CONF_MAX_OUT_PERCENT: float(user_input[CONF_MAX_OUT_PERCENT]),
                }
            )

        def number(maximum: float, step: float, unit: str) -> selector.NumberSelector:
            return selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=maximum,
                    step=step,
                    unit_of_measurement=unit,
                    mode=selector.NumberSelectorMode.BOX,
                )
            )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_MIN_OUT, default=options.get(CONF_MIN_OUT, DEFAULT_MIN_OUT)
                ): number(100, 0.5, "g"),
                vol.Required(
                    CONF_MIN_SHOT_TIME,
                    default=options.get(CONF_MIN_SHOT_TIME, DEFAULT_MIN_SHOT_TIME),
                ): number(120, 1, "s"),
                vol.Required(
                    CONF_MAX_OUT_PERCENT,
                    default=options.get(CONF_MAX_OUT_PERCENT, DEFAULT_MAX_OUT_PERCENT),
                ): number(1000, 10, "%"),
            }
        )
        return self.async_show_form(step_id="shot_filter", data_schema=schema)

    async def async_step_recipe_names(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Name the recipes. One field per recipe segment, newest first.

        Giving several segments the same name joins them into one recipe for the
        statistics (e.g. a recipe that moved to another slot).
        """
        runtime = getattr(self.config_entry, "runtime_data", None)
        coordinator = getattr(runtime, "coordinator", None)
        data = coordinator.data if coordinator else None
        if data is None or not data.segments:
            return self.async_abort(reason="no_recipes")

        names = dict(self.config_entry.options.get(CONF_SEGMENT_NAMES) or {})
        fields: dict[str, str] = {}  # field label -> segment key
        for key, segment in reversed(data.segments.items()):
            if data.is_current(key):
                period = f"seit {segment.first_time:%d.%m.%Y}" if segment.first_time else "neu"
            elif segment.first_time and segment.last_time:
                period = f"{segment.first_time:%d.%m.%Y} bis {segment.last_time:%d.%m.%Y}"
            else:
                period = "ohne Datum"
            place = f"Platz {segment.slot}" if segment.slot else "Ohne Platz"
            label = (
                f"{place} · {type_label(segment.recipe_type)} · {period} · "
                f"{segment.usage.total} Mahlungen"
            )
            fields[label] = key

        if user_input is not None:
            new_names = {
                key: (user_input.get(label) or "").strip()
                for label, key in fields.items()
                if (user_input.get(label) or "").strip()
            }
            known = set(self.config_entry.options.get(CONF_KNOWN_SEGMENTS) or [])
            known |= set(data.segments)
            for key in new_names:
                ir.async_delete_issue(
                    self.hass, DOMAIN, f"recipe_changed_{self.config_entry.entry_id}_{key}"
                )
            return self.async_create_entry(
                data={
                    **self.config_entry.options,
                    CONF_SEGMENT_NAMES: new_names,
                    CONF_KNOWN_SEGMENTS: sorted(known),
                }
            )

        existing = sorted(set(names.values()))
        schema = vol.Schema(
            {
                vol.Optional(label): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=existing,
                        custom_value=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                        sort=True,
                    )
                )
                for label in fields
            }
        )
        return self.async_show_form(
            step_id="recipe_names",
            data_schema=self.add_suggested_values_to_schema(
                schema,
                {label: names[key] for label, key in fields.items() if key in names},
            ),
        )
