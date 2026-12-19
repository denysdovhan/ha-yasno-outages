"""Yasno Outages entity."""

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import is_volyn_region
from .api.const import VOLYN_PROVIDER_NAME
from .const import DOMAIN
from .coordinator import YasnoOutagesCoordinator


class YasnoOutagesEntity(CoordinatorEntity[YasnoOutagesCoordinator]):
    """Common logic for Yasno Outages entity."""

    _attr_has_entity_name = True

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this entity."""
        manufacturer = (
            VOLYN_PROVIDER_NAME
            if is_volyn_region(self.coordinator.region_id)
            else "Yasno"
        )
        return DeviceInfo(
            translation_key="yasno_outages",
            translation_placeholders={
                "region": self.coordinator.region_name,
                "address": self.coordinator.address_name or str(self.coordinator.group),
            },
            identifiers={(DOMAIN, self.coordinator.config_entry.entry_id)},
            manufacturer=manufacturer,
            entry_type=DeviceEntryType.SERVICE,
        )
