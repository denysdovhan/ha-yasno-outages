"""
Diagnostics support for Yasno Outages.

Learn more about diagnostics:
https://developers.home-assistant.io/docs/core/integration_diagnostics
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_SCAN_INTERVAL

from .const import (
    CONF_ADDRESS_NAME,
    CONF_FILTER_PROBABLE,
    CONF_GROUP,
    CONF_HOUSE_ID,
    CONF_PROVIDER_ID,
    CONF_REGION_ID,
    CONF_STATUS_ALL_DAY_EVENTS,
    CONF_STREET_ID,
    CONF_VOLYN_CITY,
    CONF_VOLYN_HOUSE,
    CONF_VOLYN_STREET,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .data import YasnoOutagesConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,  # noqa: ARG001
    entry: YasnoOutagesConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data.coordinator
    api = entry.runtime_data.api
    data = entry.data

    return {
        "entry": {
            "entry_id": entry.entry_id,
            "version": entry.version,
            "minor_version": entry.minor_version,
            "domain": entry.domain,
            "title": entry.title,
            "state": str(entry.state),
            "data": {
                "region_id": data.get(CONF_REGION_ID),
                "provider_id": data.get(CONF_PROVIDER_ID),
                "group": data.get(CONF_GROUP),
                "street_id": data.get(CONF_STREET_ID),
                "house_id": data.get(CONF_HOUSE_ID),
                "volyn_city": data.get(CONF_VOLYN_CITY),
                "volyn_street": data.get(CONF_VOLYN_STREET),
                "volyn_house_present": bool(data.get(CONF_VOLYN_HOUSE)),
                "address_name_present": bool(data.get(CONF_ADDRESS_NAME)),
                "filter_probable": data.get(CONF_FILTER_PROBABLE),
                "status_all_day_events": data.get(CONF_STATUS_ALL_DAY_EVENTS),
                CONF_SCAN_INTERVAL: data.get(CONF_SCAN_INTERVAL),
            },
            "options": {
                "group": entry.options.get(CONF_GROUP),
                "street_id": entry.options.get(CONF_STREET_ID),
                "house_id": entry.options.get(CONF_HOUSE_ID),
                "address_name_present": bool(entry.options.get(CONF_ADDRESS_NAME)),
                "filter_probable": entry.options.get(CONF_FILTER_PROBABLE),
                "status_all_day_events": entry.options.get(CONF_STATUS_ALL_DAY_EVENTS),
                CONF_SCAN_INTERVAL: entry.options.get(CONF_SCAN_INTERVAL),
            },
        },
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "region": coordinator.region_name,
            "region_id": coordinator.region_id,
            "provider_id": coordinator.provider_id,
            "provider_name": coordinator.provider_name,
            "group": coordinator.group,
            "filter_probable": coordinator.filter_probable,
            "status_all_day_events": coordinator.status_all_day_events,
            "current_state": coordinator.current_state,
            "status_today": coordinator.status_today,
            "status_tomorrow": coordinator.status_tomorrow,
            **{
                key: value.isoformat() if value is not None else None
                for key, value in (
                    ("schedule_updated_on", coordinator.schedule_updated_on),
                    ("next_planned_outage", coordinator.next_planned_outage),
                    ("next_probable_outage", coordinator.next_probable_outage),
                    ("next_connectivity", coordinator.next_connectivity),
                )
            },
        },
        "api": {
            "region_id": api.planned.region_id,
            "provider_id": api.planned.provider_id,
            "group": api.planned.group,
            "regions_data": api.regions_data,
            "planned_outages_data": api.planned.planned_outages_data,
            "probable_outages_data": api.probable.probable_outages_data,
            "image_today_url": api.planned.image_today_url,
            "image_tomorrow_url": api.planned.image_tomorrow_url,
        },
        "error": {
            "last_exception": (
                str(coordinator.last_exception) if coordinator.last_exception else None
            ),
        },
    }
