"""Base entities for the Mahlkönig E64 WS (local) integration."""

from __future__ import annotations

from homeassistant.const import CONF_HOST
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .cloud_coordinator import E64CloudCoordinator
from .const import DOMAIN, MANUFACTURER
from .coordinator import E64ConfigEntry, E64Coordinator


def _device_info(entry: E64ConfigEntry) -> DeviceInfo:
    coordinator = entry.runtime_data.coordinator
    info = coordinator.device_info
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.device_identifier)},
        manufacturer=MANUFACTURER,
        model=info.model or "E64",
        serial_number=info.serial,
        sw_version=info.firmware,
        name=f"{MANUFACTURER} {info.model or 'E64'}",
        configuration_url=f"https://{entry.data[CONF_HOST]}/",
    )


class E64Entity(CoordinatorEntity[E64Coordinator]):
    """Common device info and unique id handling."""

    _attr_has_entity_name = True

    def __init__(self, entry: E64ConfigEntry, key: str) -> None:
        coordinator = entry.runtime_data.coordinator
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_identifier}_{key}"
        self._attr_device_info = _device_info(entry)


class E64CloudEntity(CoordinatorEntity[E64CloudCoordinator]):
    """Entity fed by the optional cloud coordinator, on the same device."""

    _attr_has_entity_name = True

    def __init__(self, entry: E64ConfigEntry, cloud: E64CloudCoordinator, key: str) -> None:
        super().__init__(cloud)
        self._attr_unique_id = f"{entry.runtime_data.coordinator.device_identifier}_{key}"
        self._attr_device_info = _device_info(entry)
