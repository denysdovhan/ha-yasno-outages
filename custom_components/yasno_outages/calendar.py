"""Calendar platform for Yasno outages integration."""

from __future__ import annotations

import datetime
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.calendar import (
    CalendarEntity,
    CalendarEntityDescription,
    CalendarEvent,
)
from homeassistant.util import dt as dt_utils

from .api.models import OutageSource
from .const import STATE_STATUS_EMERGENCY_SHUTDOWNS
from .entity import YasnoOutagesEntity
from .helpers import merge_consecutive_outages

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .api import OutageEvent
    from .coordinator import YasnoOutagesCoordinator
    from .data import YasnoOutagesConfigEntry

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class YasnoCalendarEntityDescription(CalendarEntityDescription):
    """Calendar entity description compatible with HA 2026.3+."""

    # Older HA versions don't use this field; keeping the default as None makes
    # it optional while still exposing it for newer versions that expect it.
    initial_color: str | None = None


def to_calendar_event(
    coordinator: YasnoOutagesCoordinator,
    event: OutageEvent,
) -> CalendarEvent:
    """Convert OutageEvent into Home Assistant CalendarEvent."""
    source = event.source or OutageSource.PLANNED
    summary = coordinator.event_summary_map.get(source, "Outage")
    calendar_event = CalendarEvent(
        summary=summary,
        start=event.start,
        end=event.end,
        description=event.event_type.value,
        uid=f"{source.value}-{event.start.isoformat()}",
    )
    LOGGER.debug("Calendar Event: %s", calendar_event)
    return calendar_event


def to_all_day_calendar_event(
    coordinator: YasnoOutagesCoordinator,
    date: datetime.date,
    status: str,
) -> CalendarEvent:
    """Convert status into Home Assistant all-day CalendarEvent."""
    summary = coordinator.status_event_summary_map.get(status, status)
    calendar_event = CalendarEvent(
        summary=summary,
        start=date,
        end=date + datetime.timedelta(days=1),
        description=status,
        uid=f"status-{date.isoformat()}",
    )
    LOGGER.debug("All-day event: %s", calendar_event)
    return calendar_event


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    config_entry: YasnoOutagesConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Yasno outages calendar platform."""
    LOGGER.debug("Setup new entry: %s", config_entry)
    coordinator = config_entry.runtime_data.coordinator
    async_add_entities(
        [
            YasnoPlannedOutagesCalendar(coordinator),
            YasnoProbableOutagesCalendar(coordinator),
        ]
    )


class YasnoPlannedOutagesCalendar(YasnoOutagesEntity, CalendarEntity):
    """Implementation of planned outages calendar entity."""

    def __init__(
        self,
        coordinator: YasnoOutagesCoordinator,
    ) -> None:
        """Initialize the YasnoPlannedOutagesCalendar entity."""
        super().__init__(coordinator)
        self.entity_description = YasnoCalendarEntityDescription(
            key="planned_outages",
            name="Planned Outages",
            translation_key="planned_outages",
            initial_color="yellow",
        )
        self._attr_unique_id = (
            f"{coordinator.config_entry.entry_id}-"
            f"{coordinator.group}-"
            f"{self.entity_description.key}"
        )

    @property
    def event(self) -> CalendarEvent | None:
        """Return the current or next upcoming event or None."""
        LOGGER.debug("Getting planned event at now")
        outage_event = self.coordinator.get_planned_outage_at(dt_utils.now())
        if not outage_event:
            return None
        return to_calendar_event(self.coordinator, outage_event)

    def get_all_day_status_event(
        self,
        date: datetime.date | None,
        status: str | None,
        start_date: datetime.datetime,
        end_date: datetime.datetime,
    ) -> CalendarEvent | None:
        """Create a status event for a specific date."""
        if (
            self.coordinator.emergency_status_only
            and status != STATE_STATUS_EMERGENCY_SHUTDOWNS
        ):
            return None
        if date and status and start_date.date() <= date <= end_date.date():
            return to_all_day_calendar_event(self.coordinator, date, status)
        return None

    async def async_get_events(
        self,
        hass: HomeAssistant,  # noqa: ARG002
        start_date: datetime.datetime,
        end_date: datetime.datetime,
    ) -> list[CalendarEvent]:
        """Return calendar events within a datetime range."""
        LOGGER.debug(
            'Getting planned events between "%s" -> "%s"', start_date, end_date
        )
        events = self.coordinator.get_planned_events_between(start_date, end_date)
        events = merge_consecutive_outages(events)

        if preserved := self.coordinator.get_preserved_events_between(
            start_date, end_date
        ):
            events.extend(merge_consecutive_outages(preserved))
            events.sort(key=lambda event: event.start.timestamp())

        calendar_events = [
            to_calendar_event(self.coordinator, event) for event in events
        ]

        if self.coordinator.status_all_day_events:
            if today_status := self.get_all_day_status_event(
                self.coordinator.today_date,
                self.coordinator.status_today,
                start_date,
                end_date,
            ):
                calendar_events.append(today_status)

            if tomorrow_status := self.get_all_day_status_event(
                self.coordinator.tomorrow_date,
                self.coordinator.status_tomorrow,
                start_date,
                end_date,
            ):
                calendar_events.append(tomorrow_status)

        return calendar_events


class YasnoProbableOutagesCalendar(YasnoOutagesEntity, CalendarEntity):
    """Implementation of probable outages calendar entity."""

    def __init__(
        self,
        coordinator: YasnoOutagesCoordinator,
    ) -> None:
        """Initialize the YasnoProbableOutagesCalendar entity."""
        super().__init__(coordinator)
        self.entity_description = YasnoCalendarEntityDescription(
            key="probable_outages",
            name="Probable Outages",
            translation_key="probable_outages",
            initial_color="lightgrey",
        )
        self._attr_unique_id = (
            f"{coordinator.config_entry.entry_id}-"
            f"{coordinator.group}-"
            f"{self.entity_description.key}"
        )

    @property
    def event(self) -> CalendarEvent | None:
        """Return the current or next upcoming probable event or None."""
        LOGGER.debug("Getting probable event at now")
        outage_event = self.coordinator.get_probable_outage_at(dt_utils.now())
        if not outage_event:
            return None

        if self.coordinator.filter_probable:
            planned_dates = self.coordinator.get_planned_dates()
            if outage_event.start.date() in planned_dates:
                return None

        return to_calendar_event(self.coordinator, outage_event)

    async def async_get_events(
        self,
        hass: HomeAssistant,  # noqa: ARG002
        start_date: datetime.datetime,
        end_date: datetime.datetime,
    ) -> list[CalendarEvent]:
        """Return probable calendar events within a datetime range."""
        LOGGER.debug(
            'Getting probable events between "%s" -> "%s"', start_date, end_date
        )
        events = self.coordinator.get_probable_events_between(start_date, end_date)

        # Filter out probable events on days with planned outages if configured
        if self.coordinator.filter_probable:
            planned_dates = self.coordinator.get_planned_dates()
            events = [
                event for event in events if event.start.date() not in planned_dates
            ]

        events = merge_consecutive_outages(events)

        return [to_calendar_event(self.coordinator, event) for event in events]
