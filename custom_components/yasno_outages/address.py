"""Recover stale address IDs during integration setup."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.exceptions import ConfigEntryNotReady

from .api import YasnoApiError, YasnoNotFoundError
from .const import (
    CONF_ADDRESS_NAME,
    CONF_CITY_ID,
    CONF_HOUSE_ID,
    CONF_HOUSE_NAME,
    CONF_PROVIDER_ID,
    CONF_REGION_ID,
    CONF_STREET_ID,
    CONF_STREET_NAME,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .api import YasnoApi
    from .data import YasnoOutagesConfigEntry

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResolvedAddress:
    """Street and house verified against Yasno."""

    street_id: int
    street_name: str
    house_id: int
    house_name: str


def _address_candidates(entry: YasnoOutagesConfigEntry) -> list[tuple[str, str]]:
    """Prefer verified names, otherwise try possible house numbers in the label."""
    street_name = entry.data.get(CONF_STREET_NAME)
    house_name = entry.data.get(CONF_HOUSE_NAME)
    if street_name and house_name:
        return [(street_name, house_name)]
    # Legacy entries have only "<street> <house>"; a wrong split fails to match.
    words = (entry.data.get(CONF_ADDRESS_NAME) or "").split()
    return [
        (" ".join(words[:index]), " ".join(words[index:]))
        for index, word in enumerate(words)
        if index and word[0].isdigit()
    ]


async def _async_find_unique_address(
    api: YasnoApi,
    entry: YasnoOutagesConfigEntry,
) -> ResolvedAddress | None:
    """Reject duplicate names and competing interpretations of a legacy label."""
    region_id = entry.data[CONF_REGION_ID]
    provider_id = entry.data[CONF_PROVIDER_ID]
    city_id = entry.data.get(CONF_CITY_ID)
    match = None
    for street_name, house_name in _address_candidates(entry):
        streets = await api.fetch_streets(
            region_id=region_id,
            provider_id=provider_id,
            query=street_name,
            city_id=city_id,
        )
        streets = _exact_matches(streets, street_name)
        if not streets:
            continue
        if len(streets) > 1:
            return None

        street_id = streets[0]["id"]
        houses = await api.fetch_houses(
            region_id=region_id,
            provider_id=provider_id,
            street_id=street_id,
            query=house_name,
            city_id=city_id,
        )
        houses = _exact_matches(houses, house_name)
        if not houses:
            continue
        if len(houses) > 1 or match is not None:
            return None

        match = ResolvedAddress(street_id, street_name, houses[0]["id"], house_name)
    return match


def _exact_matches(items: list[dict], name: str) -> list[dict]:
    target = name.strip().casefold()
    return [item for item in items if str(item["value"]).strip().casefold() == target]


async def async_recover_address(
    hass: HomeAssistant,
    entry: YasnoOutagesConfigEntry,
    api: YasnoApi,
) -> str | None:
    """Save replacement IDs only after Yasno confirms the outage group."""
    try:
        address = await _async_find_unique_address(api, entry)
        if address is None:
            return None
        group = await api.fetch_group_by_address(
            region_id=entry.data[CONF_REGION_ID],
            provider_id=entry.data[CONF_PROVIDER_ID],
            street_id=address.street_id,
            house_id=address.house_id,
            city_id=entry.data.get(CONF_CITY_ID),
        )
    except YasnoNotFoundError:
        return None
    except (YasnoApiError, TimeoutError) as err:
        raise ConfigEntryNotReady from err

    if not group:
        return None

    hass.config_entries.async_update_entry(
        entry,
        data={
            **entry.data,
            CONF_STREET_ID: address.street_id,
            CONF_HOUSE_ID: address.house_id,
            CONF_STREET_NAME: address.street_name,
            CONF_HOUSE_NAME: address.house_name,
        },
    )
    LOGGER.info("Address IDs changed, re-resolved to group %s", group)
    return group
