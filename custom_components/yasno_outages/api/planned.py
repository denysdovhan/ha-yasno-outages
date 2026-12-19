"""Planned outages API for Yasno."""

import datetime
import logging
from typing import Literal

import aiohttp

from .base import BaseYasnoApi
from .const import (
    API_KEY_DATE,
    API_KEY_STATUS,
    API_KEY_TODAY,
    API_KEY_TOMORROW,
    API_KEY_UPDATED_ON,
    PLANNED_OUTAGES_ENDPOINT,
)
from .models import OutageEvent, OutageSource, YasnoApiError
from .volyn import VolynAddress, VolynOutagesClient, is_volyn_region

LOGGER = logging.getLogger(__name__)


class PlannedOutagesApi(BaseYasnoApi):
    """API for fetching planned outages data."""

    def __init__(
        self,
        region_id: int | None = None,
        provider_id: int | None = None,
        group: str | None = None,
        *,
        volyn_address: VolynAddress | None = None,
    ) -> None:
        """Initialize the PlannedOutagesApi."""
        super().__init__(region_id, provider_id, group)
        self.planned_outages_data = None
        self.volyn_address = volyn_address
        self.volyn_detected_queue: str | None = None
        self.image_today_url: str | None = None
        self.image_tomorrow_url: str | None = None

    async def fetch_planned_outages_data(self) -> None:
        """Fetch planned outages data for the configured region and provider."""
        if not self.region_id or not self.provider_id:
            LOGGER.warning(
                "Region ID and Provider ID must be set before fetching planned outages",
            )
            return

        if is_volyn_region(self.region_id):
            if (
                self.volyn_address is None
                or not self.volyn_address.city
                or not self.volyn_address.street
            ):
                LOGGER.warning(
                    "Volyn city and street must be set before fetching planned outages",
                )
                return
            result = await VolynOutagesClient().fetch_planned_outages(
                city=self.volyn_address.city,
                street=self.volyn_address.street,
                house=self.volyn_address.house,
                fallback_group=self.group,
            )
            self.planned_outages_data = result.planned_outages_data
            self.volyn_detected_queue = result.detected_queue
            self.image_today_url = result.image_today_url
            self.image_tomorrow_url = result.image_tomorrow_url
            return

        url = PLANNED_OUTAGES_ENDPOINT.format(
            region_id=self.region_id,
            dso_id=self.provider_id,
        )

        async with aiohttp.ClientSession() as session:
            data = await self._get_data(session, url)
        if not isinstance(data, dict):
            msg = "Unexpected planned outages response format"
            raise YasnoApiError(msg)
        self.planned_outages_data = data

    def get_groups(self) -> list[str]:
        """Get groups from planned outages data."""
        if not self.planned_outages_data:
            return []
        return list(self.planned_outages_data.keys())

    def get_planned_outages_data(self) -> dict | None:
        """Get data for the configured group."""
        if not self.planned_outages_data or self.group not in self.planned_outages_data:
            return None
        return self.planned_outages_data[self.group]

    def get_planned_dates(self) -> list[datetime.date]:
        """Get dates for which planned schedule is available."""
        dates = []
        group_data = self.get_planned_outages_data()
        if not group_data:
            return dates

        for day_key in (API_KEY_TODAY, API_KEY_TOMORROW):
            if day_key not in group_data:
                continue

            day_data = group_data[day_key]
            if API_KEY_DATE not in day_data:
                continue

            day_date = datetime.datetime.fromisoformat(day_data[API_KEY_DATE]).date()
            dates.append(day_date)

        return dates

    def _parse_day_schedule(
        self,
        day_data: dict,
        date: datetime.datetime,
    ) -> list[OutageEvent]:
        """Parse schedule for a single day."""
        slots = self._parse_raw_slots(day_data.get("slots", []))
        return self._parse_slots_to_events(slots, date, OutageSource.PLANNED)

    def _parse_day_events(
        self,
        group_data: dict,
        day_key: str,
    ) -> list[OutageEvent]:
        """Parse events for a specific day (today or tomorrow) from group data."""
        if day_key not in group_data:
            return []

        day_data = group_data[day_key]
        if API_KEY_DATE not in day_data:
            return []

        day_date = datetime.datetime.fromisoformat(day_data[API_KEY_DATE])
        return self._parse_day_schedule(day_data, day_date)

    def get_updated_on(self) -> datetime.datetime | None:
        """Get the updated on timestamp for the configured group."""
        group_data = self.get_planned_outages_data()
        if not group_data or API_KEY_UPDATED_ON not in group_data:
            return None
        return datetime.datetime.fromisoformat(group_data[API_KEY_UPDATED_ON])

    def get_data_by_day(self, day: Literal["today", "tomorrow"]) -> dict | None:
        """Get the data for a specific day."""
        group_data = self.get_planned_outages_data()
        if not group_data or day not in group_data:
            return None

        return group_data[day]

    def get_status_by_day(self, day: Literal["today", "tomorrow"]) -> str | None:
        """Get the status for a specific day."""
        day_data = self.get_data_by_day(day)
        if not day_data:
            return None

        return day_data.get(API_KEY_STATUS)

    def get_status_today(self) -> str | None:
        """Get the status for today."""
        return self.get_status_by_day(API_KEY_TODAY)

    def get_status_tomorrow(self) -> str | None:
        """Get the status for tomorrow."""
        return self.get_status_by_day(API_KEY_TOMORROW)

    def get_date_by_day(
        self, day: Literal["today", "tomorrow"]
    ) -> datetime.date | None:
        """Get the date for a specific day."""
        day_data = self.get_data_by_day(day)
        if not day_data or API_KEY_DATE not in day_data:
            return None

        return datetime.datetime.fromisoformat(day_data[API_KEY_DATE]).date()

    def get_today_date(self) -> datetime.date | None:
        """Get today's date."""
        return self.get_date_by_day(API_KEY_TODAY)

    def get_tomorrow_date(self) -> datetime.date | None:
        """Get tomorrow's date."""
        return self.get_date_by_day(API_KEY_TOMORROW)

    def get_current_event(self, at: datetime.datetime) -> OutageEvent | None:
        """Get the current event."""
        at = self.to_ua_time(at)
        all_events = self.get_events_between(at, at + datetime.timedelta(days=1))
        at_timestamp = at.timestamp()
        for event in all_events:
            if event.start.timestamp() <= at_timestamp < event.end.timestamp():
                return event
        return None

    def get_events_between(
        self,
        start_date: datetime.datetime,
        end_date: datetime.datetime,
    ) -> list[OutageEvent]:
        """Get all events within the date range."""
        if not self.planned_outages_data or self.group not in self.planned_outages_data:
            return []

        events = []
        group_data = self.get_planned_outages_data()
        if not group_data:
            return events

        # Parse today and tomorrow events using the helper function
        events.extend(self._parse_day_events(group_data, API_KEY_TODAY))
        events.extend(self._parse_day_events(group_data, API_KEY_TOMORROW))

        # Sort events by start time and filter by date range
        events = sorted(events, key=lambda event: event.start)

        # Filter events that intersect with the requested range
        start_timestamp = self.to_ua_time(start_date).timestamp()
        end_timestamp = self.to_ua_time(end_date).timestamp()
        return [
            event
            for event in events
            if (
                event.start.timestamp() <= end_timestamp
                and event.end.timestamp() >= start_timestamp
            )
        ]

    async def fetch_data(self) -> None:
        """Fetch all required data."""
        # Regions are fetched by _resolve_ids, so only fetch planned outages
        await self.fetch_planned_outages_data()
