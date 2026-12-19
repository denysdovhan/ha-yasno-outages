"""Volynoblenergo (energy.volyn.ua) planned outages parser and async client."""

from __future__ import annotations

import datetime as dt
import logging
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any

import aiohttp

from .const import (
    API_KEY_DATE,
    API_KEY_STATUS,
    API_KEY_TODAY,
    API_KEY_TOMORROW,
    API_KEY_UPDATED_ON,
    API_STATUS_NO_OUTAGES,
    API_STATUS_SCHEDULE_APPLIES,
    API_STATUS_WAITING_FOR_SCHEDULE,
    EVENT_NAME_NOT_PLANNED,
    EVENT_NAME_OUTAGE,
    UA_TZ,
    VOLYN_DEFAULT_GROUP,
    VOLYN_FORM_URL,
    VOLYN_INNETI_API_URL,
    VOLYN_INNETI_IMAGE_TODAY_KEY,
    VOLYN_INNETI_IMAGE_TOMORROW_KEY,
    VOLYN_INNETI_MEDIA_BASE,
    VOLYN_POST_URL,
    VOLYN_PROVIDER_ID,
    VOLYN_PROVIDER_NAME,
    VOLYN_REGION_ID,
    VOLYN_REGION_NAME,
)
from .models import YasnoApiError

LOGGER = logging.getLogger(__name__)

DEFAULT_TIMEOUT_SECS = 30
INNETI_TIMEOUT_SECS = 15
MIN_TABLE_COLUMNS = 7
MINUTES_PER_HOUR = 60
MINUTES_PER_DAY = 24 * MINUTES_PER_HOUR

VOLYN_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

VOLYN_DEFAULT_HEADERS: dict[str, str] = {
    "User-Agent": VOLYN_USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "uk-UA,uk;q=0.9,en;q=0.8",
}

VOLYN_POST_HEADERS: dict[str, str] = {
    "Content-Type": "application/x-www-form-urlencoded",
    "Origin": "https://energy.volyn.ua",
    "Referer": VOLYN_FORM_URL,
}

INNETI_HEADERS: dict[str, str] = {
    "User-Agent": VOLYN_USER_AGENT,
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://voe-poweron.inneti.net",
    "Referer": "https://voe-poweron.inneti.net/",
}

# Normalize Cyrillic/Latin lookalike letters for reliable house matching
CYR_TO_LAT = str.maketrans(
    "АВЕКМНОРСТХавекмнорстх",
    "ABEKMHOPCTXabekmhopctx",
)

DATE_OPTION_RE = re.compile(r'<option[^>]+value=["\'](\d{4}-\d{2}-\d{2})["\']')
UPDATED_AT_RE = re.compile(r"Оновлено:\s*(\d{2}-\d{2}-\d{4}\s+\d{2}:\d{2})")
INTERVAL_RE = re.compile(r"\d{2}:\d{2}-\d{2}:\d{2}")
HOUSE_SPLIT_RE = re.compile(r"[,;]+")
WHITESPACE_RE = re.compile(r"\s+")

HEADER_DISTRICT = "Район"
MARKER_BACK_TO_FORM = "Повернутись до форми пошуку"
MARKER_FILTER = "Фільтр:"
MARKER_NOT_FOUND = "Вибраної адреси у графіках не знайдено"  # noqa: RUF001


def is_volyn_region(region_id: int | None) -> bool:
    """Return True if the given region ID corresponds to Volynoblenergo."""
    return region_id == VOLYN_REGION_ID


def get_volyn_region_data() -> dict[str, Any]:
    """Return a fresh region metadata dictionary for Volynoblenergo."""
    return {
        "hasCities": True,
        "id": VOLYN_REGION_ID,
        "value": VOLYN_REGION_NAME,
        "dsos": [
            {
                "id": VOLYN_PROVIDER_ID,
                "name": VOLYN_PROVIDER_NAME,
            }
        ],
    }


def normalize_house(value: str) -> str:
    """Normalize a house number by folding whitespace, case, and Cyrillic homoglyphs."""
    return WHITESPACE_RE.sub("", value.strip().upper().translate(CYR_TO_LAT))


def parse_available_dates(html: str) -> list[str]:
    """Extract ordered unique YYYY-MM-DD dates from the search form select element."""
    return list(dict.fromkeys(DATE_OPTION_RE.findall(html)))


def parse_updated_on(
    updated_str: str | None,
    fallback: dt.datetime,
) -> str:
    """Parse Volynoblenergo 'DD-MM-YYYY HH:MM' timestamp into Kyiv ISO-8601 format."""
    if updated_str:
        try:
            parsed = dt.datetime.strptime(
                updated_str.strip(),
                "%d-%m-%Y %H:%M",
            ).replace(tzinfo=UA_TZ)
        except ValueError:
            LOGGER.debug("Failed to parse Volyn updated_at '%s'", updated_str)
        else:
            return parsed.isoformat()
    return fallback.isoformat()


class GpvTableParser(HTMLParser):
    """Parse the HTML outage schedule results table returned by pagephp.php."""

    def __init__(self) -> None:
        """Initialize the HTML table parser."""
        super().__init__()
        self.in_table = False
        self.in_tr = False
        self.in_td = False
        self.rows: list[list[str]] = []
        self._current_row: list[str] = []
        self._current_cell: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        """Track table, row, cell, and line break start tags."""
        attrs_dict = dict(attrs)
        if tag == "table" and "table" in (attrs_dict.get("class") or ""):
            self.in_table = True
        elif self.in_table and tag == "tr":
            self.in_tr = True
            self._current_row = []
        elif self.in_tr and tag in ("td", "th"):
            self.in_td = True
            self._current_cell = []
        elif self.in_td and tag == "br":
            self._current_cell.append("\n")

    def handle_endtag(self, tag: str) -> None:
        """Finalize table, row, and cell elements."""
        if tag == "table" and self.in_table:
            self.in_table = False
        elif tag == "tr" and self.in_tr:
            self.in_tr = False
            if self._current_row:
                self.rows.append(self._current_row)
        elif tag in ("td", "th") and self.in_td:
            self.in_td = False
            text = "".join(self._current_cell).strip()
            self._current_row.append(text)

    def handle_data(self, data: str) -> None:
        """Collect text content inside table cells."""
        if self.in_td:
            self._current_cell.append(data)


@dataclass(frozen=True)
class VolynAddress:
    """Address parameters for querying energy.volyn.ua."""

    city: str
    street: str
    house: str | None = None


@dataclass(frozen=True)
class VolynDayParseResult:
    """Parsed schedule result for a single date from energy.volyn.ua."""

    found: bool
    queue: str | None
    intervals: list[str]
    updated_at: str | None
    date_available: bool = True
    houses_matched: str | None = None


@dataclass(frozen=True)
class VolynFetchResult:
    """Normalized Volynoblenergo schedule data compatible with PlannedOutagesApi."""

    planned_outages_data: dict[str, Any]
    detected_queue: str | None
    group_key: str
    image_today_url: str | None
    image_tomorrow_url: str | None


def parse_schedule_html(html: str, house: str | None = None) -> VolynDayParseResult:
    """Extract queue, outage intervals, and update time from pagephp.php HTML."""
    updated_match = UPDATED_AT_RE.search(html)
    updated_at = updated_match.group(1) if updated_match else None

    if MARKER_BACK_TO_FORM in html and MARKER_FILTER not in html:
        msg = "Volynoblenergo session rejected by server"
        raise YasnoApiError(msg)

    if MARKER_NOT_FOUND in html:
        return VolynDayParseResult(
            found=False,
            queue=None,
            intervals=[],
            updated_at=updated_at,
        )

    parser = GpvTableParser()
    parser.feed(html)

    data_rows = [
        row
        for row in parser.rows
        if len(row) >= MIN_TABLE_COLUMNS and row[0] != HEADER_DISTRICT
    ]
    if not data_rows:
        return VolynDayParseResult(
            found=False,
            queue=None,
            intervals=[],
            updated_at=updated_at,
        )

    selected_row = _select_row_for_house(data_rows, house)
    queue = selected_row[4].strip() or None
    intervals = INTERVAL_RE.findall(selected_row[6])

    return VolynDayParseResult(
        found=True,
        queue=queue,
        intervals=intervals,
        updated_at=updated_at,
        houses_matched=selected_row[3].strip(),
    )


def _select_row_for_house(
    data_rows: list[list[str]],
    house: str | None,
) -> list[str]:
    """Select the table row matching the house number, or fall back to the first row."""
    if house:
        target_house = normalize_house(house)
        for row in data_rows:
            houses_in_row = [
                normalize_house(item)
                for item in HOUSE_SPLIT_RE.split(row[3])
                if item.strip()
            ]
            if target_house in houses_in_row:
                return row
    return data_rows[0]


def _interval_to_minutes(interval: str) -> tuple[int, int] | None:
    """Convert an 'HH:MM-HH:MM' interval string to (start_min, end_min) in 0..1440."""
    try:
        start_str, end_str = interval.split("-", maxsplit=1)
        start_h, start_m = (int(part) for part in start_str.split(":", maxsplit=1))
        end_h, end_m = (int(part) for part in end_str.split(":", maxsplit=1))
    except ValueError:
        LOGGER.warning("Skipping malformed Volyn interval: %s", interval)
        return None

    start_min = start_h * MINUTES_PER_HOUR + start_m
    end_min = end_h * MINUTES_PER_HOUR + end_m
    if end_min <= start_min < MINUTES_PER_DAY:
        end_min = MINUTES_PER_DAY

    start_min = max(0, min(start_min, MINUTES_PER_DAY))
    end_min = max(0, min(end_min, MINUTES_PER_DAY))
    if end_min <= start_min:
        return None
    return start_min, end_min


def intervals_to_slots(
    intervals: list[str],
    *,
    include_not_planned: bool = True,
) -> list[dict[str, int | str]]:
    """Convert 'HH:MM-HH:MM' outage intervals into full-day Yasno-format slots."""
    parsed_bounds: list[tuple[int, int]] = []
    for interval in intervals:
        bounds = _interval_to_minutes(interval)
        if bounds is not None:
            parsed_bounds.append(bounds)

    if not parsed_bounds:
        if include_not_planned:
            return [
                {
                    "start": 0,
                    "end": MINUTES_PER_DAY,
                    "type": EVENT_NAME_NOT_PLANNED,
                }
            ]
        return []

    parsed_bounds.sort()
    merged: list[tuple[int, int]] = [parsed_bounds[0]]
    for start_min, end_min in parsed_bounds[1:]:
        prev_start, prev_end = merged[-1]
        if start_min <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end_min))
        else:
            merged.append((start_min, end_min))

    slots: list[dict[str, int | str]] = []
    cursor = 0
    for start_min, end_min in merged:
        if include_not_planned and start_min > cursor:
            slots.append(
                {
                    "start": cursor,
                    "end": start_min,
                    "type": EVENT_NAME_NOT_PLANNED,
                }
            )
        slots.append(
            {
                "start": start_min,
                "end": end_min,
                "type": EVENT_NAME_OUTAGE,
            }
        )
        cursor = end_min

    if include_not_planned and cursor < MINUTES_PER_DAY:
        slots.append(
            {
                "start": cursor,
                "end": MINUTES_PER_DAY,
                "type": EVENT_NAME_NOT_PLANNED,
            }
        )

    return slots


def _build_day_block(
    day_date: dt.date,
    intervals: list[str],
    status: str,
) -> dict[str, Any]:
    """Build a Yasno-compatible day schedule block ('today' or 'tomorrow')."""
    include_not_planned = status != API_STATUS_WAITING_FOR_SCHEDULE
    day_midnight = dt.datetime.combine(
        day_date,
        dt.time.min,
        tzinfo=UA_TZ,
    )
    return {
        "slots": intervals_to_slots(
            intervals,
            include_not_planned=include_not_planned,
        ),
        API_KEY_DATE: day_midnight.isoformat(),
        API_KEY_STATUS: status,
    }


def _extract_inneti_image_url(data: Any) -> str | None:
    """Extract the full schedule image URL from an Inneti options JSON payload."""
    if not isinstance(data, dict):
        return None
    members = data.get("hydra:member")
    if not isinstance(members, list) or not members or not isinstance(members[0], dict):
        return None
    val = str(members[0].get("value") or "").strip()
    if not val:
        return None
    return val if val.startswith("http") else f"{VOLYN_INNETI_MEDIA_BASE}{val}"


class VolynOutagesClient:
    """Async client for fetching Volynoblenergo outage schedules."""

    def __init__(self, timeout_secs: int = DEFAULT_TIMEOUT_SECS) -> None:
        """Initialize the Volynoblenergo client."""
        self.timeout_secs = timeout_secs

    async def query_date(
        self,
        date_str: str,
        city: str,
        street: str,
        house: str | None = None,
    ) -> VolynDayParseResult:
        """
        Query energy.volyn.ua for a single date.

        Each POST requires a fresh GET to the form page within the same cookie session
        because the server validates a one-time PHP session flag.
        """
        timeout = aiohttp.ClientTimeout(total=self.timeout_secs)
        cookie_jar = aiohttp.CookieJar(unsafe=True)

        try:
            async with aiohttp.ClientSession(
                cookie_jar=cookie_jar,
                headers=VOLYN_DEFAULT_HEADERS,
                timeout=timeout,
            ) as session:
                async with session.get(VOLYN_FORM_URL) as form_resp:
                    form_resp.raise_for_status()
                    form_html = await form_resp.text(errors="replace")

                available_dates = parse_available_dates(form_html)
                if available_dates and date_str not in available_dates:
                    return VolynDayParseResult(
                        found=False,
                        queue=None,
                        intervals=[],
                        updated_at=None,
                        date_available=False,
                    )

                payload = {
                    "formGpvDate": date_str,
                    "formCity": city,
                    "formStreet": street,
                    "searchForm": "searchFromForm",
                }
                async with session.post(
                    VOLYN_POST_URL,
                    data=payload,
                    headers=VOLYN_POST_HEADERS,
                ) as search_resp:
                    search_resp.raise_for_status()
                    result_html = await search_resp.text(errors="replace")
        except (aiohttp.ClientError, TimeoutError) as err:
            msg = f"Failed to fetch Volynoblenergo schedule for {date_str}"
            raise YasnoApiError(msg) from err

        return parse_schedule_html(result_html, house)

    async def fetch_inneti_image(self, option_key: str) -> str | None:
        """Fetch official schedule PNG URL from the Volynoblenergo Inneti API."""
        timeout = aiohttp.ClientTimeout(total=INNETI_TIMEOUT_SECS)
        try:
            async with (
                aiohttp.ClientSession(headers=INNETI_HEADERS, timeout=timeout) as s,
                s.get(
                    VOLYN_INNETI_API_URL,
                    params={"option_key": option_key},
                ) as resp,
            ):
                resp.raise_for_status()
                data = await resp.json()
        except (
            aiohttp.ClientError,
            aiohttp.ContentTypeError,
            TimeoutError,
            ValueError,
        ):
            LOGGER.debug("Could not fetch Volyn Inneti image for %s", option_key)
            return None

        return _extract_inneti_image_url(data)

    async def fetch_planned_outages(
        self,
        city: str,
        street: str,
        house: str | None = None,
        *,
        fallback_group: str | None = None,
        now: dt.datetime | None = None,
    ) -> VolynFetchResult:
        """Fetch today and tomorrow schedules and normalize to Yasno planned format."""
        current_time = (
            now.astimezone(UA_TZ) if now is not None else dt.datetime.now(UA_TZ)
        )
        today_date = current_time.date()
        tomorrow_date = today_date + dt.timedelta(days=1)

        today_res = await self.query_date(
            today_date.isoformat(),
            city=city,
            street=street,
            house=house,
        )
        tomorrow_res = await self.query_date(
            tomorrow_date.isoformat(),
            city=city,
            street=street,
            house=house,
        )

        img_today = await self.fetch_inneti_image(VOLYN_INNETI_IMAGE_TODAY_KEY)
        img_tomorrow = await self.fetch_inneti_image(VOLYN_INNETI_IMAGE_TOMORROW_KEY)

        detected_queue = today_res.queue or tomorrow_res.queue
        group_key = fallback_group or detected_queue or VOLYN_DEFAULT_GROUP

        if today_res.intervals:
            today_status = API_STATUS_SCHEDULE_APPLIES
        elif today_res.date_available:
            today_status = API_STATUS_NO_OUTAGES
        else:
            today_status = API_STATUS_WAITING_FOR_SCHEDULE

        if tomorrow_res.intervals:
            tomorrow_status = API_STATUS_SCHEDULE_APPLIES
        elif img_tomorrow:
            tomorrow_status = API_STATUS_NO_OUTAGES
        else:
            tomorrow_status = API_STATUS_WAITING_FOR_SCHEDULE

        updated_on = parse_updated_on(
            today_res.updated_at or tomorrow_res.updated_at,
            fallback=current_time,
        )

        planned_outages_data = {
            group_key: {
                API_KEY_TODAY: _build_day_block(
                    today_date,
                    today_res.intervals,
                    today_status,
                ),
                API_KEY_TOMORROW: _build_day_block(
                    tomorrow_date,
                    tomorrow_res.intervals,
                    tomorrow_status,
                ),
                API_KEY_UPDATED_ON: updated_on,
            }
        }

        return VolynFetchResult(
            planned_outages_data=planned_outages_data,
            detected_queue=detected_queue,
            group_key=group_key,
            image_today_url=img_today,
            image_tomorrow_url=img_tomorrow,
        )
