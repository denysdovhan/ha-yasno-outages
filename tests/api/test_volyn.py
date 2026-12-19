"""Tests for Volynoblenergo (energy.volyn.ua) parser and integration."""

from __future__ import annotations

import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.yasno_outages import async_setup_entry
from custom_components.yasno_outages.api import (
    OutageEventType,
    YasnoApi,
    YasnoApiError,
)
from custom_components.yasno_outages.api.const import (
    API_STATUS_NO_OUTAGES,
    API_STATUS_SCHEDULE_APPLIES,
    API_STATUS_WAITING_FOR_SCHEDULE,
    UA_TZ,
    VOLYN_PROVIDER_ID,
    VOLYN_PROVIDER_NAME,
    VOLYN_REGION_ID,
    VOLYN_REGION_NAME,
)
from custom_components.yasno_outages.api.volyn import (
    VolynAddress,
    VolynDayParseResult,
    VolynFetchResult,
    VolynOutagesClient,
    get_volyn_region_data,
    intervals_to_slots,
    normalize_house,
    parse_available_dates,
    parse_schedule_html,
    parse_updated_on,
)
from custom_components.yasno_outages.config_flow import YasnoOutagesConfigFlow
from custom_components.yasno_outages.const import (
    CONF_ADDRESS_NAME,
    CONF_FILTER_PROBABLE,
    CONF_GROUP,
    CONF_PRESERVE_SCHEDULE,
    CONF_PROVIDER_ID,
    CONF_REGION,
    CONF_REGION_ID,
    CONF_STATUS_ALL_DAY_EVENTS,
    CONF_VOLYN_CITY,
    CONF_VOLYN_HOUSE,
    CONF_VOLYN_STREET,
    DOMAIN,
)

SAMPLE_FORM_HTML = """
<html><body>
<select id="formGpvDate" name="formGpvDate">
  <option value="2026-12-19">19.12.2026</option>
  <option value="2026-12-20">20.12.2026</option>
  <option value="2026-12-19">19.12.2026</option>
</select>
</body></html>
"""

SAMPLE_RESULTS_HTML = """
<html><body>
<div>Оновлено: 19-12-2026 14:35</div>
<div>Фільтр: Луцьк, Товарова</div>
<table class="table table-bordered">
  <tr>
    <th>Район</th>
    <th>Нас. пункт</th>
    <th>Вулиця</th>
    <th>Будинок</th>
    <th>Черга</th>
    <th>Дата відключення</th>
    <th>Години відключення</th>
  </tr>
  <tr>
    <td>Луцький</td>
    <td>Луцьк</td>
    <td>Товарова</td>
    <td>1, 2, 3</td>
    <td>1.2</td>
    <td>2026-12-19</td>
    <td>08:00-10:30<br>14:00-16:00</td>
  </tr>
  <tr>
    <td>Луцький</td>
    <td>Луцьк</td>
    <td>Товарова</td>
    <td>10, 10А, 15, 18</td>
    <td>3.1</td>
    <td>2026-12-19</td>
    <td>17:30-20:00<br>22:00-00:00</td>
  </tr>
</table>
</body></html>
"""  # noqa: RUF001

SAMPLE_NOT_FOUND_HTML = """
<html><body>
<div>Оновлено: 19-12-2026 14:35</div>
<div>Фільтр: Луцьк, Товарова</div>
<div>Вибраної адреси у графіках не знайдено</div>
</body></html>
"""  # noqa: RUF001

SAMPLE_SESSION_REJECTED_HTML = """
<html><body>
<a href="/hrafik-vidkliuchen/">Повернутись до форми пошуку</a>
</body></html>
"""


class TestVolynParsing:
    """Test pure parsing utilities for Volynoblenergo HTML and slots."""

    def test_normalize_house_cyrillic_and_latin(self) -> None:
        """Cyrillic and Latin lookalikes normalize identically."""
        assert normalize_house(" 10А ") == normalize_house("10a")  # noqa: RUF001
        assert normalize_house("10 А") == "10A"  # noqa: RUF001

    def test_parse_available_dates_deduplicates_in_order(self) -> None:
        """Available dates preserve order without duplicates."""
        assert parse_available_dates(SAMPLE_FORM_HTML) == [
            "2026-12-19",
            "2026-12-20",
        ]

    def test_parse_updated_on_valid_and_fallback(self) -> None:
        """Valid Ukrainian date-time string parses into Kyiv timezone ISO format."""
        fallback = dt.datetime(2026, 12, 19, 12, 0, tzinfo=UA_TZ)
        parsed = parse_updated_on("19-12-2026 14:35", fallback=fallback)
        assert parsed == "2026-12-19T14:35:00+02:00"
        assert parse_updated_on(None, fallback=fallback) == fallback.isoformat()
        assert parse_updated_on("invalid", fallback=fallback) == fallback.isoformat()

    def test_parse_schedule_html_matches_house_with_latin_homoglyph(self) -> None:
        """House lookup matches Cyrillic house letter when user passes Latin 10A."""
        result = parse_schedule_html(SAMPLE_RESULTS_HTML, house="10A")
        assert result.found is True
        assert result.queue == "3.1"
        assert result.intervals == ["17:30-20:00", "22:00-00:00"]
        assert result.updated_at == "19-12-2026 14:35"

    def test_parse_schedule_html_falls_back_to_first_row_without_house(self) -> None:
        """Without a house number, the first matching street row is selected."""
        result = parse_schedule_html(SAMPLE_RESULTS_HTML, house=None)
        assert result.found is True
        assert result.queue == "1.2"
        assert result.intervals == ["08:00-10:30", "14:00-16:00"]

    def test_parse_schedule_html_not_found(self) -> None:
        """Not-found banner yields found=False and empty intervals."""
        result = parse_schedule_html(SAMPLE_NOT_FOUND_HTML, house="10А")  # noqa: RUF001
        assert result.found is False
        assert result.queue is None
        assert result.intervals == []
        assert result.updated_at == "19-12-2026 14:35"

    def test_parse_schedule_html_session_rejected_raises(self) -> None:
        """Rejected PHP session raises YasnoApiError."""
        with pytest.raises(YasnoApiError, match="session rejected"):
            parse_schedule_html(SAMPLE_SESSION_REJECTED_HTML, house="10А")  # noqa: RUF001

    def test_intervals_to_slots_full_day_and_midnight(self) -> None:
        """Intervals convert to full 0..1440 minute NotPlanned + Definite slots."""
        slots = intervals_to_slots(["17:30-20:00", "22:00-00:00"])
        assert slots == [
            {"start": 0, "end": 1050, "type": "NotPlanned"},
            {"start": 1050, "end": 1200, "type": "Definite"},
            {"start": 1200, "end": 1320, "type": "NotPlanned"},
            {"start": 1320, "end": 1440, "type": "Definite"},
        ]

    def test_intervals_to_slots_merges_overlapping(self) -> None:
        """Overlapping or touching intervals merge cleanly."""
        slots = intervals_to_slots(["10:00-12:00", "11:30-13:00"])
        assert slots == [
            {"start": 0, "end": 600, "type": "NotPlanned"},
            {"start": 600, "end": 780, "type": "Definite"},
            {"start": 780, "end": 1440, "type": "NotPlanned"},
        ]

    def test_intervals_to_slots_empty(self) -> None:
        """Empty intervals produce full-day NotPlanned or [] for waiting status."""
        assert intervals_to_slots([], include_not_planned=True) == [
            {"start": 0, "end": 1440, "type": "NotPlanned"}
        ]
        assert intervals_to_slots([], include_not_planned=False) == []


class TestVolynClientAndApi:
    """Test VolynOutagesClient and YasnoApi facade integration."""

    async def test_query_date_get_then_post(self) -> None:
        """query_date performs GET on form page followed by POST to pagephp.php."""
        form_resp = AsyncMock()
        form_resp.raise_for_status = MagicMock()
        form_resp.text = AsyncMock(return_value=SAMPLE_FORM_HTML)

        post_resp = AsyncMock()
        post_resp.raise_for_status = MagicMock()
        post_resp.text = AsyncMock(return_value=SAMPLE_RESULTS_HTML)

        with (
            patch("aiohttp.ClientSession.get") as mock_get,
            patch("aiohttp.ClientSession.post") as mock_post,
        ):
            mock_get.return_value.__aenter__.return_value = form_resp
            mock_post.return_value.__aenter__.return_value = post_resp

            client = VolynOutagesClient()
            result = await client.query_date(
                "2026-12-19",
                city="Луцьк",
                street="Товарова",
                house="10А",  # noqa: RUF001
            )

        assert result.found is True
        assert result.queue == "3.1"
        assert result.intervals == ["17:30-20:00", "22:00-00:00"]
        mock_get.assert_called_once()
        mock_post.assert_called_once()

    async def test_fetch_planned_outages_normalizes_for_yasno_api(self) -> None:
        """Volyn data integrates cleanly with planned and probable outage APIs."""
        now = dt.datetime(2026, 12, 19, 18, 0, tzinfo=UA_TZ)
        today_res = VolynDayParseResult(
            found=True,
            queue="3.1",
            intervals=["17:30-20:00"],
            updated_at="19-12-2026 14:00",
        )
        tomorrow_res = VolynDayParseResult(
            found=False,
            queue=None,
            intervals=[],
            updated_at=None,
            date_available=False,
        )

        client = VolynOutagesClient()
        with (
            patch.object(
                client,
                "query_date",
                AsyncMock(side_effect=[today_res, tomorrow_res]),
            ),
            patch.object(
                client,
                "fetch_inneti_image",
                AsyncMock(
                    side_effect=[
                        "https://api-voe-poweron.inneti.net/media/today.png",
                        None,
                    ]
                ),
            ),
        ):
            fetch_result = await client.fetch_planned_outages(
                city="Луцьк",
                street="Товарова",
                house="10А",  # noqa: RUF001
                now=now,
            )

        assert fetch_result.detected_queue == "3.1"
        assert fetch_result.group_key == "3.1"
        assert (
            fetch_result.image_today_url
            == "https://api-voe-poweron.inneti.net/media/today.png"
        )
        assert fetch_result.image_tomorrow_url is None

        api = YasnoApi(
            region_id=VOLYN_REGION_ID,
            provider_id=VOLYN_PROVIDER_ID,
            group="3.1",
            volyn_address=VolynAddress(
                city="Луцьк",
                street="Товарова",
                house="10А",  # noqa: RUF001
            ),
        )
        with patch(
            "custom_components.yasno_outages.api.planned.VolynOutagesClient.fetch_planned_outages",
            AsyncMock(return_value=fetch_result),
        ):
            await api.planned.fetch_data()
            await api.probable.fetch_data()

        assert api.planned.get_status_today() == API_STATUS_SCHEDULE_APPLIES
        assert api.planned.get_status_tomorrow() == API_STATUS_WAITING_FOR_SCHEDULE
        assert api.probable.probable_outages_data == {}

        current_event = api.planned.get_current_event(now)
        assert current_event is not None
        assert current_event.event_type == OutageEventType.DEFINITE
        assert current_event.start == dt.datetime(2026, 12, 19, 17, 30, tzinfo=UA_TZ)
        assert current_event.end == dt.datetime(2026, 12, 19, 20, 0, tzinfo=UA_TZ)

        before_event = api.planned.get_current_event(
            dt.datetime(2026, 12, 19, 12, 0, tzinfo=UA_TZ)
        )
        assert before_event is not None
        assert before_event.event_type == OutageEventType.NOT_PLANNED

    async def test_fetch_planned_outages_no_outages_tomorrow_with_image(self) -> None:
        """Tomorrow with image published and no address hits maps to NoOutages."""
        now = dt.datetime(2026, 12, 19, 18, 0, tzinfo=UA_TZ)
        empty_today = VolynDayParseResult(
            found=False,
            queue=None,
            intervals=[],
            updated_at="19-12-2026 14:00",
            date_available=True,
        )
        empty_tomorrow = VolynDayParseResult(
            found=False,
            queue=None,
            intervals=[],
            updated_at="19-12-2026 14:00",
            date_available=True,
        )

        client = VolynOutagesClient()
        with (
            patch.object(
                client,
                "query_date",
                AsyncMock(side_effect=[empty_today, empty_tomorrow]),
            ),
            patch.object(
                client,
                "fetch_inneti_image",
                AsyncMock(
                    side_effect=[
                        "https://api-voe-poweron.inneti.net/media/today.png",
                        "https://api-voe-poweron.inneti.net/media/tomorrow.png",
                    ]
                ),
            ),
        ):
            fetch_result = await client.fetch_planned_outages(
                city="Луцьк",
                street="Товарова",
                house="10А",  # noqa: RUF001
                fallback_group="3.1",
                now=now,
            )

        group_block = fetch_result.planned_outages_data["3.1"]
        assert group_block["today"]["status"] == API_STATUS_NO_OUTAGES
        assert group_block["tomorrow"]["status"] == API_STATUS_NO_OUTAGES

    async def test_yasno_api_fetch_regions_appends_volyn(self, regions_data) -> None:
        """YasnoApi.fetch_regions includes Volyn region alongside Yasno regions."""
        api = YasnoApi()
        with patch.object(
            api.planned,
            "_get_data",
            AsyncMock(return_value=regions_data),
        ):
            await api.fetch_regions()

        volyn = api.get_region_by_id(VOLYN_REGION_ID)
        assert volyn is not None
        assert volyn["value"] == VOLYN_REGION_NAME
        provider = api.get_provider_by_id(VOLYN_REGION_ID, VOLYN_PROVIDER_ID)
        assert provider is not None
        assert provider["name"] == VOLYN_PROVIDER_NAME


class TestVolynConfigFlowAndSetup:
    """Test Volynoblenergo config flow and entry setup."""

    async def test_config_flow_volyn_address_flow(self, regions_data) -> None:
        """Selecting Volyn region routes to volyn_address and creates entry."""
        flow = YasnoOutagesConfigFlow()
        flow.context = {"source": "user"}
        flow.api.regions_data = [*regions_data, get_volyn_region_data()]
        flow.api.fetch_regions = AsyncMock()

        step = await flow.async_step_user({CONF_REGION: str(VOLYN_REGION_ID)})
        assert step["type"] == "form"
        assert step["step_id"] == "volyn_address"
        assert flow.data[CONF_REGION_ID] == VOLYN_REGION_ID
        assert flow.data[CONF_PROVIDER_ID] == VOLYN_PROVIDER_ID

        fake_result = VolynFetchResult(
            planned_outages_data={},
            detected_queue="3.1",
            group_key="3.1",
            image_today_url=None,
            image_tomorrow_url=None,
        )
        with patch(
            "custom_components.yasno_outages.config_flow.VolynOutagesClient.fetch_planned_outages",
            AsyncMock(return_value=fake_result),
        ):
            pref_step = await flow.async_step_volyn_address(
                {
                    CONF_VOLYN_CITY: "Луцьк",
                    CONF_VOLYN_STREET: "Товарова",
                    CONF_VOLYN_HOUSE: "10А",  # noqa: RUF001
                    CONF_GROUP: "",
                }
            )

        assert pref_step["step_id"] == "preferences"
        created = await flow.async_step_preferences(
            {
                CONF_FILTER_PROBABLE: True,
                CONF_STATUS_ALL_DAY_EVENTS: True,
                CONF_PRESERVE_SCHEDULE: True,
            }
        )
        assert created["type"] == "create_entry"
        assert created["data"][CONF_REGION_ID] == VOLYN_REGION_ID
        assert created["data"][CONF_PROVIDER_ID] == VOLYN_PROVIDER_ID
        assert created["data"][CONF_VOLYN_CITY] == "Луцьк"
        assert created["data"][CONF_VOLYN_STREET] == "Товарова"
        assert created["data"][CONF_VOLYN_HOUSE] == "10А"  # noqa: RUF001
        assert created["data"][CONF_GROUP] == "3.1"
        assert created["data"][CONF_ADDRESS_NAME] == "Луцьк, Товарова 10А"  # noqa: RUF001
        assert VOLYN_PROVIDER_NAME in created["title"]
        assert "(3.1)" in created["title"]

    async def test_setup_volyn_entry_skips_yasno_regions_fetch(self) -> None:
        """Volyn entry boots without requiring app.yasno.ua regions endpoint."""
        hass = MagicMock()
        hass.config_entries = MagicMock()
        hass.config_entries.async_forward_entry_setups = AsyncMock()
        hass.config_entries.flow.async_init = AsyncMock()

        entry = MagicMock()
        entry.entry_id = "volyn-entry-1"
        entry.domain = DOMAIN
        entry.title = "Волиньобленерго Луцьк, Товарова 10А (3.1)"  # noqa: RUF001
        entry.data = {
            CONF_REGION_ID: VOLYN_REGION_ID,
            CONF_PROVIDER_ID: VOLYN_PROVIDER_ID,
            CONF_GROUP: "3.1",
            CONF_VOLYN_CITY: "Луцьк",
            CONF_VOLYN_STREET: "Товарова",
            CONF_VOLYN_HOUSE: "10А",  # noqa: RUF001
            CONF_ADDRESS_NAME: "Луцьк, Товарова 10А",  # noqa: RUF001
        }
        entry.options = {}
        entry.version = 4
        entry.minor_version = 0
        entry.add_update_listener = MagicMock(return_value=MagicMock())
        entry.async_on_unload = MagicMock()
        entry.async_get_active_flows.return_value = []

        coordinator = MagicMock()
        coordinator.async_config_entry_first_refresh = AsyncMock()

        with (
            patch(
                "custom_components.yasno_outages.api.base.BaseYasnoApi.fetch_regions",
                AsyncMock(side_effect=AssertionError("Should not call Yasno regions")),
            ),
            patch(
                "custom_components.yasno_outages.YasnoOutagesCoordinator",
                return_value=coordinator,
            ),
            patch(
                "custom_components.yasno_outages.async_check_and_create_repair",
                AsyncMock(),
            ),
            patch(
                "custom_components.yasno_outages.async_delete_stale_address_issue",
                AsyncMock(),
            ),
            patch(
                "custom_components.yasno_outages.async_get_loaded_integration",
                return_value=MagicMock(),
            ),
        ):
            assert await async_setup_entry(hass, entry) is True

        api = entry.runtime_data.api
        assert api.planned.region_id == VOLYN_REGION_ID
        assert api.planned.volyn_address == VolynAddress(
            city="Луцьк",
            street="Товарова",
            house="10А",  # noqa: RUF001
        )
