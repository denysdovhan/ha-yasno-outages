"""Config flow for Yasno Outages integration."""

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from .api import VolynOutagesClient, YasnoApi, YasnoApiError, is_volyn_region
from .const import (
    CONF_ADDRESS_NAME,
    CONF_FILTER_PROBABLE,
    CONF_GROUP,
    CONF_HOUSE_ID,
    CONF_HOUSE_NAME,
    CONF_PRESERVE_SCHEDULE,
    CONF_PROVIDER,
    CONF_PROVIDER_ID,
    CONF_REGION,
    CONF_REGION_ID,
    CONF_STATUS_ALL_DAY_EVENTS,
    CONF_STEP_HOUSE,
    CONF_STEP_HOUSE_QUERY,
    CONF_STEP_STREET,
    CONF_STEP_STREET_QUERY,
    CONF_STREET_ID,
    CONF_STREET_NAME,
    CONF_VOLYN_CITY,
    CONF_VOLYN_HOUSE,
    CONF_VOLYN_STREET,
    DEFAULT_PRESERVE_SCHEDULE,
    DOMAIN,
    LOCATION_CONFIG_KEYS,
    YASNO_GROUP_URL,
)

LOGGER = logging.getLogger(__name__)

SETUP_MODE_GROUP = "group"
SETUP_MODE_ADDRESS = "address"


def get_config_value(
    entry: ConfigEntry | None,
    key: str,
    default: Any = None,
) -> Any:
    """Get a value from the config entry or default."""
    if entry is not None:
        return entry.options.get(key, entry.data.get(key, default))
    return default


def build_entry_title(*, region: str, provider: str, group: str) -> str:
    """Build a descriptive title from region, provider, and group."""
    return f"Yasno {region} {provider} {group}"


def build_address_entry_title(
    *,
    region: str,
    street: str,
    house: str,
) -> str:
    """Build a descriptive title from region, provider, and address."""
    return f"Yasno {region} {street} {house}"


def build_volyn_entry_title(
    *,
    provider: str,
    address: str,
    group: str,
) -> str:
    """Build a descriptive title for a Volynoblenergo entry."""
    return f"{provider} {address} ({group})"


def build_volyn_address_schema(
    config_entry: ConfigEntry | None,
) -> vol.Schema:
    """Build the schema for Volynoblenergo address input."""
    return vol.Schema(
        {
            vol.Required(
                CONF_VOLYN_CITY,
                default=get_config_value(config_entry, CONF_VOLYN_CITY, "") or "",
            ): str,
            vol.Required(
                CONF_VOLYN_STREET,
                default=get_config_value(config_entry, CONF_VOLYN_STREET, "") or "",
            ): str,
            vol.Optional(
                CONF_VOLYN_HOUSE,
                default=get_config_value(config_entry, CONF_VOLYN_HOUSE, "") or "",
            ): str,
            vol.Optional(
                CONF_GROUP,
                default=get_config_value(config_entry, CONF_GROUP, "") or "",
            ): str,
        }
    )


def build_region_schema(
    api: YasnoApi,
    config_entry: ConfigEntry | None,
) -> vol.Schema:
    """Build the schema for the region selection step."""
    regions = api.get_regions()
    region_options = build_select_options(build_lookup_options(regions))
    return vol.Schema(
        {
            vol.Required(
                CONF_REGION,
                default=str(get_config_value(config_entry, CONF_REGION_ID, "")),
            ): SelectSelector(
                SelectSelectorConfig(
                    options=region_options,
                    translation_key="region",
                ),
            ),
        },
    )


def build_provider_schema(
    api: YasnoApi,
    config_entry: ConfigEntry | None,
    data: dict,
) -> vol.Schema:
    """Build the schema for the provider selection step."""
    region_id = data[CONF_REGION_ID]
    providers = api.get_providers_for_region(region_id)
    provider_options = build_select_options(
        {str(provider["id"]): provider["name"] for provider in providers}
    )

    return vol.Schema(
        {
            vol.Required(
                CONF_PROVIDER,
                default=str(get_config_value(config_entry, CONF_PROVIDER_ID, "")),
            ): SelectSelector(
                SelectSelectorConfig(
                    options=provider_options,
                    translation_key="provider",
                ),
            ),
        },
    )


def build_group_schema(
    groups: list[str],
    config_entry: ConfigEntry | None,
) -> vol.Schema:
    """Build the schema for the group selection step."""
    return vol.Schema(
        {
            vol.Required(
                CONF_GROUP,
                default=get_config_value(config_entry, CONF_GROUP),
            ): SelectSelector(
                SelectSelectorConfig(
                    options=groups,
                    translation_key="group",
                ),
            ),
        },
    )


def build_select_options(options: dict[str, str]) -> list[SelectOptionDict]:
    """Build select options from a value map."""
    return [
        SelectOptionDict(
            label=value,
            value=key,
        )
        for key, value in options.items()
    ]


def build_lookup_options(items: list[dict[str, Any]]) -> dict[str, str]:
    """Build selector options map from API lookup items."""
    return {str(item["id"]): item["value"] for item in items}


def build_street_query_schema() -> vol.Schema:
    """Build the schema for street search query."""
    return vol.Schema({vol.Required(CONF_STEP_STREET_QUERY): str})


def build_street_schema(options: dict[str, str]) -> vol.Schema:
    """Build the schema for street selection."""
    return vol.Schema(
        {
            vol.Required(CONF_STEP_STREET): SelectSelector(
                SelectSelectorConfig(options=build_select_options(options)),
            ),
        }
    )


def build_house_query_schema() -> vol.Schema:
    """Build the schema for house search query."""
    return vol.Schema({vol.Required(CONF_STEP_HOUSE_QUERY): str})


def build_house_schema(options: dict[str, str]) -> vol.Schema:
    """Build the schema for house selection."""
    return vol.Schema(
        {
            vol.Required(CONF_STEP_HOUSE): SelectSelector(
                SelectSelectorConfig(options=build_select_options(options)),
            ),
        }
    )


def build_preferences_schema(
    config_entry: ConfigEntry | None,
) -> vol.Schema:
    """Build the schema for preferences."""
    return vol.Schema(
        {
            vol.Optional(
                CONF_SCAN_INTERVAL,
                default=get_config_value(
                    config_entry,
                    CONF_SCAN_INTERVAL,
                    default=15,
                ),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=1,
                    max=60,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement="min",
                )
            ),
            vol.Required(
                CONF_FILTER_PROBABLE,
                default=get_config_value(
                    config_entry, CONF_FILTER_PROBABLE, default=True
                ),
            ): bool,
            vol.Required(
                CONF_STATUS_ALL_DAY_EVENTS,
                default=get_config_value(
                    config_entry,
                    CONF_STATUS_ALL_DAY_EVENTS,
                    default=True,
                ),
            ): bool,
            vol.Required(
                CONF_PRESERVE_SCHEDULE,
                default=get_config_value(
                    config_entry,
                    CONF_PRESERVE_SCHEDULE,
                    default=DEFAULT_PRESERVE_SCHEDULE,
                ),
            ): bool,
        },
    )


class YasnoOutagesOptionsFlow(OptionsFlow):
    """Handle options flow for Yasno Outages."""

    def __init__(self) -> None:
        """Initialize options flow."""
        self.api = YasnoApi()
        self.data: dict[str, Any] = {}

    async def async_step_init(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Handle options."""
        if user_input is not None:
            LOGGER.debug("Updating options: %s", user_input)
            self.data.update(user_input)
            return self.async_create_entry(title="", data=self.data)

        return self.async_show_form(
            step_id="init",
            data_schema=build_preferences_schema(self.config_entry),
        )


class YasnoOutagesConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Yasno Outages."""

    VERSION = 4
    MINOR_VERSION = 0

    def __init__(self) -> None:
        """Initialize config flow."""
        self.api = YasnoApi()
        self.data: dict[str, Any] = {}
        self._street_options: dict[str, str] = {}
        self._house_options: dict[str, str] = {}
        self._street_name = ""
        self._house_name = ""
        self._is_reconfigure = False

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> YasnoOutagesOptionsFlow:  # noqa: ARG004
        """Get the options flow for this handler."""
        return YasnoOutagesOptionsFlow()

    def _active_config_entry(self) -> ConfigEntry | None:
        """Return config entry for reconfigure source."""
        if self._is_reconfigure:
            return self._get_reconfigure_entry()
        return None

    def _build_entry_data(self) -> dict[str, Any]:
        """Build config-entry data from current flow data."""
        common_data: dict[str, Any] = {
            CONF_REGION_ID: self.data[CONF_REGION_ID],
            CONF_PROVIDER_ID: self.data[CONF_PROVIDER_ID],
            CONF_FILTER_PROBABLE: self.data[CONF_FILTER_PROBABLE],
            CONF_STATUS_ALL_DAY_EVENTS: self.data[CONF_STATUS_ALL_DAY_EVENTS],
            CONF_PRESERVE_SCHEDULE: self.data[CONF_PRESERVE_SCHEDULE],
        }
        if is_volyn_region(self.data[CONF_REGION_ID]):
            return {
                **common_data,
                CONF_GROUP: self.data[CONF_GROUP],
                CONF_VOLYN_CITY: self.data[CONF_VOLYN_CITY],
                CONF_VOLYN_STREET: self.data[CONF_VOLYN_STREET],
                CONF_VOLYN_HOUSE: self.data.get(CONF_VOLYN_HOUSE, ""),
                CONF_ADDRESS_NAME: self.data[CONF_ADDRESS_NAME],
            }
        if self.data.get(CONF_GROUP):
            return {**common_data, CONF_GROUP: self.data[CONF_GROUP]}
        return {
            **common_data,
            CONF_STREET_ID: self.data[CONF_STREET_ID],
            CONF_HOUSE_ID: self.data[CONF_HOUSE_ID],
            CONF_ADDRESS_NAME: f"{self._street_name} {self._house_name}",
            CONF_STREET_NAME: self._street_name,
            CONF_HOUSE_NAME: self._house_name,
        }

    def _build_entry_title(self) -> str:
        """Build config-entry title from current flow data."""
        region = self.api.get_region_by_id(self.data[CONF_REGION_ID])
        if is_volyn_region(self.data[CONF_REGION_ID]):
            provider = self.api.get_provider_by_id(
                self.data[CONF_REGION_ID], self.data[CONF_PROVIDER_ID]
            )
            return build_volyn_entry_title(
                provider=provider["name"],
                address=self.data[CONF_ADDRESS_NAME],
                group=self.data[CONF_GROUP],
            )
        if self.data.get(CONF_GROUP):
            provider = self.api.get_provider_by_id(
                self.data[CONF_REGION_ID], self.data[CONF_PROVIDER_ID]
            )
            return build_entry_title(
                region=region["value"],
                provider=provider["name"],
                group=self.data[CONF_GROUP],
            )
        return build_address_entry_title(
            region=region["value"],
            street=self._street_name,
            house=self._house_name,
        )

    def _build_reconfigure_options(self, config_entry: ConfigEntry) -> dict[str, Any]:
        """Build options map preserving existing preferences."""
        options = dict(config_entry.options)
        for key in LOCATION_CONFIG_KEYS:
            options.pop(key, None)
        scan_interval = self.data.get(
            CONF_SCAN_INTERVAL,
            get_config_value(config_entry, CONF_SCAN_INTERVAL, default=15),
        )
        options.update(
            {
                CONF_SCAN_INTERVAL: scan_interval,
                CONF_FILTER_PROBABLE: self.data[CONF_FILTER_PROBABLE],
                CONF_STATUS_ALL_DAY_EVENTS: self.data[CONF_STATUS_ALL_DAY_EVENTS],
                CONF_PRESERVE_SCHEDULE: self.data[CONF_PRESERVE_SCHEDULE],
            }
        )
        return options

    async def async_step_reconfigure(
        self,
        user_input: dict | None = None,
    ) -> ConfigFlowResult:
        """Handle reconfiguration of an existing entry."""
        errors: dict[str, str] = {}
        self._is_reconfigure = True
        config_entry = self._active_config_entry()
        if config_entry is None:
            return self.async_abort(reason="unknown")

        if not self.data:
            self.data = dict(config_entry.data)
            self.data.update(config_entry.options)

        if user_input is not None:
            self.data[CONF_REGION_ID] = int(user_input[CONF_REGION])
            return await self.async_step_provider()

        try:
            await self.api.fetch_regions()
        except Exception:  # noqa: BLE001
            errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=build_region_schema(api=self.api, config_entry=config_entry),
            errors=errors,
        )

    async def async_step_user(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Handle the initial step."""
        if user_input is not None:
            LOGGER.debug("Region selected: %s", user_input)
            self.data[CONF_REGION_ID] = int(user_input[CONF_REGION])
            return await self.async_step_provider()

        await self.api.fetch_regions()

        return self.async_show_form(
            step_id="user",
            data_schema=build_region_schema(
                api=self.api,
                config_entry=self._active_config_entry(),
            ),
        )

    async def async_step_provider(
        self,
        user_input: dict | None = None,
    ) -> ConfigFlowResult:
        """Handle the provider step."""
        if user_input is not None:
            LOGGER.debug("Provider selected: %s", user_input)
            self.data[CONF_PROVIDER_ID] = int(user_input[CONF_PROVIDER])
            if is_volyn_region(self.data[CONF_REGION_ID]):
                return await self.async_step_volyn_address()
            return await self.async_step_method()

        region_id = self.data[CONF_REGION_ID]
        providers = self.api.get_providers_for_region(region_id)

        # If only one provider available, auto-select it and proceed
        if len(providers) == 1:
            provider_name = providers[0]["name"]
            LOGGER.debug("Auto-selecting only available provider: %s", provider_name)
            self.data[CONF_PROVIDER_ID] = providers[0]["id"]
            if is_volyn_region(region_id):
                return await self.async_step_volyn_address()
            return await self.async_step_method()

        return self.async_show_form(
            step_id="provider",
            data_schema=build_provider_schema(
                api=self.api,
                config_entry=self._active_config_entry(),
                data=self.data,
            ),
        )

    async def async_step_volyn_address(
        self,
        user_input: dict | None = None,
    ) -> ConfigFlowResult:
        """Handle Volynoblenergo address input and live schedule verification."""
        errors: dict[str, str] = {}

        if user_input is not None:
            city = user_input.get(CONF_VOLYN_CITY, "").strip()
            street = user_input.get(CONF_VOLYN_STREET, "").strip()
            house = user_input.get(CONF_VOLYN_HOUSE, "").strip()
            fallback_group = user_input.get(CONF_GROUP, "").strip()

            if not city:
                errors["base"] = "volyn_city_required"
            elif not street:
                errors["base"] = "volyn_street_required"
            else:
                try:
                    result = await VolynOutagesClient().fetch_planned_outages(
                        city=city,
                        street=street,
                        house=house or None,
                        fallback_group=fallback_group or None,
                    )
                except YasnoApiError, TimeoutError:
                    errors["base"] = "cannot_connect"
                else:
                    resolved_group = (
                        result.detected_queue or fallback_group or result.group_key
                    )
                    address_name = (
                        f"{city}, {street} {house}" if house else f"{city}, {street}"
                    )
                    self.data.update(
                        {
                            CONF_VOLYN_CITY: city,
                            CONF_VOLYN_STREET: street,
                            CONF_VOLYN_HOUSE: house,
                            CONF_ADDRESS_NAME: address_name,
                            CONF_GROUP: resolved_group,
                            CONF_STREET_ID: None,
                            CONF_HOUSE_ID: None,
                        }
                    )
                    return await self.async_step_preferences()

        return self.async_show_form(
            step_id="volyn_address",
            data_schema=build_volyn_address_schema(self._active_config_entry()),
            errors=errors,
        )

    async def async_step_method(
        self,
        user_input: dict | None = None,  # noqa: ARG002
    ) -> ConfigFlowResult:
        """Handle setup method selection."""
        return self.async_show_menu(
            step_id="method",
            menu_options=[SETUP_MODE_ADDRESS, SETUP_MODE_GROUP],
        )

    async def async_step_address(
        self,
        user_input: dict | None = None,  # noqa: ARG002
    ) -> ConfigFlowResult:
        """Handle address setup method."""
        self.data.pop(CONF_GROUP, None)
        return await self.async_step_street_query()

    async def async_step_street_query(
        self,
        user_input: dict | None = None,
    ) -> ConfigFlowResult:
        """Handle street search query."""
        errors: dict[str, str] = {}

        if user_input is not None:
            query = user_input[CONF_STEP_STREET_QUERY].strip()
            if not query:
                errors["base"] = "street_query_required"
            else:
                try:
                    streets = await self.api.fetch_streets(
                        region_id=self.data[CONF_REGION_ID],
                        provider_id=self.data[CONF_PROVIDER_ID],
                        query=query,
                    )
                except Exception:  # noqa: BLE001
                    errors["base"] = "cannot_connect"
                else:
                    if not streets:
                        errors["base"] = "no_streets"
                    else:
                        if len(streets) == 1:
                            street = streets[0]
                            self.data[CONF_STREET_ID] = street["id"]
                            self._street_name = street["value"]
                            return await self.async_step_house_query()
                        self._street_options = build_lookup_options(streets)
                        return await self.async_step_street()

        return self.async_show_form(
            step_id="street_query",
            data_schema=build_street_query_schema(),
            errors=errors,
        )

    async def async_step_street(
        self,
        user_input: dict | None = None,
    ) -> ConfigFlowResult:
        """Handle street selection."""
        errors: dict[str, str] = {}

        if user_input is not None:
            street_id = user_input[CONF_STEP_STREET]
            street_name = self._street_options.get(street_id)
            if not street_name:
                errors["base"] = "no_streets"
            else:
                self.data[CONF_STREET_ID] = int(street_id)
                self._street_name = street_name
                return await self.async_step_house_query()

        return self.async_show_form(
            step_id="street",
            data_schema=build_street_schema(self._street_options),
            errors=errors,
        )

    async def async_step_house(
        self,
        user_input: dict | None = None,
    ) -> ConfigFlowResult:
        """Handle house selection."""
        errors: dict[str, str] = {}

        if user_input is not None:
            house_id = user_input[CONF_STEP_HOUSE]
            house_name = self._house_options.get(house_id)
            if not house_name:
                errors["base"] = "no_houses"
            else:
                self.data[CONF_HOUSE_ID] = int(house_id)
                self._house_name = house_name
                street_id = self.data.get(CONF_STREET_ID)
                try:
                    group = await self.api.fetch_group_by_address(
                        region_id=self.data[CONF_REGION_ID],
                        provider_id=self.data[CONF_PROVIDER_ID],
                        street_id=street_id,
                        house_id=self.data.get(CONF_HOUSE_ID),
                    )
                except Exception:  # noqa: BLE001
                    errors["base"] = "cannot_connect"
                else:
                    if not group:
                        errors["base"] = "no_group"
                    else:
                        return await self.async_step_preferences()
        return self.async_show_form(
            step_id="house",
            data_schema=build_house_schema(self._house_options),
            errors=errors,
        )

    async def async_step_house_query(
        self,
        user_input: dict | None = None,
    ) -> ConfigFlowResult:
        """Handle house search query."""
        errors: dict[str, str] = {}

        if user_input is not None:
            query = user_input[CONF_STEP_HOUSE_QUERY].strip()
            if not query:
                errors["base"] = "house_query_required"
            else:
                street_id = self.data.get(CONF_STREET_ID)
                try:
                    houses = await self.api.fetch_houses(
                        region_id=self.data[CONF_REGION_ID],
                        provider_id=self.data[CONF_PROVIDER_ID],
                        street_id=street_id,
                        query=query,
                    )
                except Exception:  # noqa: BLE001
                    errors["base"] = "cannot_connect"
                else:
                    if not houses:
                        errors["base"] = "no_houses"
                    else:
                        self._house_options = build_lookup_options(houses)
                        return await self.async_step_house()

        return self.async_show_form(
            step_id="house_query",
            data_schema=build_house_query_schema(),
            errors=errors,
        )

    async def async_step_preferences(
        self,
        user_input: dict | None = None,
    ) -> ConfigFlowResult:
        """Handle preferences before entry creation."""
        if user_input is not None:
            self.data.update(user_input)
            data = self._build_entry_data()
            title = self._build_entry_title()
            if self.source == SOURCE_RECONFIGURE:
                config_entry = self._active_config_entry()
                if config_entry is None:
                    return self.async_abort(reason="unknown")
                return self.async_update_reload_and_abort(
                    config_entry,
                    title=title,
                    data=data,
                    options=self._build_reconfigure_options(config_entry),
                )
            return self.async_create_entry(title=title, data=data)

        return self.async_show_form(
            step_id="preferences",
            data_schema=build_preferences_schema(self._active_config_entry()),
        )

    async def async_step_group(
        self,
        user_input: dict | None = None,
    ) -> ConfigFlowResult:
        """Handle the group step."""
        self.data.update(
            {
                CONF_STREET_ID: None,
                CONF_HOUSE_ID: None,
                CONF_ADDRESS_NAME: None,
            }
        )
        if user_input is not None:
            LOGGER.debug("User input: %s", user_input)
            self.data.update(user_input)
            return await self.async_step_preferences()

        # Fetch groups for the selected region/provider
        temp_api = YasnoApi(
            region_id=self.data[CONF_REGION_ID],
            provider_id=self.data[CONF_PROVIDER_ID],
        )
        await temp_api.planned.fetch_planned_outages_data()
        groups = temp_api.planned.get_groups()

        return self.async_show_form(
            step_id="group",
            data_schema=build_group_schema(groups, self._active_config_entry()),
            description_placeholders={"yasno_group_url": YASNO_GROUP_URL},
        )
