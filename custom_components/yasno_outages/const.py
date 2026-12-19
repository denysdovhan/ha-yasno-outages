"""Constants for the Yasno Outages integration."""

from typing import Final

DOMAIN: Final = "yasno_outages"
NAME: Final = "Yasno Outages"
YASNO_GROUP_URL: Final = "https://static.yasno.ua/kyiv/outages"

# Configuration option
CONF_REGION_ID: Final = "region_id"
CONF_PROVIDER_ID: Final = "provider_id"
CONF_GROUP: Final = "group"
CONF_STREET_ID: Final = "street_id"
CONF_HOUSE_ID: Final = "house_id"
CONF_ADDRESS_NAME: Final = "address_name"
CONF_STREET_NAME: Final = "street_name"
CONF_HOUSE_NAME: Final = "house_name"
CONF_VOLYN_CITY: Final = "volyn_city"
CONF_VOLYN_STREET: Final = "volyn_street"
CONF_VOLYN_HOUSE: Final = "volyn_house"
CONF_FILTER_PROBABLE: Final = "filter_probable"
CONF_PRESERVE_SCHEDULE: Final = "preserve_schedule"
CONF_STATUS_ALL_DAY_EVENTS: Final = "status_all_day_events"
DEFAULT_PRESERVE_SCHEDULE: Final = True

CONF_REGION: Final = "region"  # Deprecated in entry data, use CONF_REGION_ID
CONF_PROVIDER: Final = "provider"  # Deprecated in entry data, use CONF_PROVIDER_ID
CONF_CITY: Final = "city"  # Deprecated, use CONF_REGION
CONF_SERVICE: Final = "service"  # Deprecated, use CONF_PROVIDER

LOCATION_CONFIG_KEYS: Final = (
    CONF_REGION,
    CONF_PROVIDER,
    CONF_REGION_ID,
    CONF_PROVIDER_ID,
    CONF_GROUP,
    CONF_STREET_ID,
    CONF_HOUSE_ID,
    CONF_ADDRESS_NAME,
    CONF_STREET_NAME,
    CONF_HOUSE_NAME,
    CONF_VOLYN_CITY,
    CONF_VOLYN_STREET,
    CONF_VOLYN_HOUSE,
)

# Config-flow step fields
CONF_STEP_SETUP_MODE: Final = "setup_mode"
CONF_STEP_STREET_QUERY: Final = "street_query"
CONF_STEP_HOUSE_QUERY: Final = "house_query"
CONF_STEP_STREET: Final = "street"
CONF_STEP_HOUSE: Final = "house"

# Provider name simplification
PROVIDER_DTEK_FULL: Final = "ДТЕК КИЇВСЬКІ ЕЛЕКТРОМЕРЕЖІ"
PROVIDER_DTEK_SHORT: Final = "ДТЕК"

# Horizon constants for event lookahead
PLANNED_OUTAGE_LOOKAHEAD = 1  # day
PROBABLE_OUTAGE_LOOKAHEAD = 7  # days

# Values
STATE_NORMAL: Final = "normal"
STATE_OUTAGE: Final = "outage"

# Attribute keys
ATTR_EVENT_TYPE: Final = "event_type"
ATTR_EVENT_START: Final = "event_start"
ATTR_EVENT_END: Final = "event_end"
ATTR_QUEUE: Final = "queue"
ATTR_IMAGE_TODAY_URL: Final = "image_today_url"
ATTR_IMAGE_TOMORROW_URL: Final = "image_tomorrow_url"

# Status states
STATE_STATUS_NO_OUTAGES: Final = "no_outages"
STATE_STATUS_SCHEDULE_APPLIES: Final = "schedule_applies"
STATE_STATUS_WAITING_FOR_SCHEDULE: Final = "waiting_for_schedule"
STATE_STATUS_EMERGENCY_SHUTDOWNS: Final = "emergency_shutdowns"

# Keys
TRANSLATION_KEY_EVENT_PLANNED_OUTAGE: Final = (
    f"component.{DOMAIN}.common.planned_electricity_outage"
)
TRANSLATION_KEY_EVENT_PROBABLE_OUTAGE: Final = (
    f"component.{DOMAIN}.common.probable_electricity_outage"
)
TRANSLATION_KEY_STATUS_NO_OUTAGES: Final = (
    f"component.{DOMAIN}.common.status_no_outages"
)
TRANSLATION_KEY_STATUS_SCHEDULE_APPLIES: Final = (
    f"component.{DOMAIN}.common.status_schedule_applies"
)
TRANSLATION_KEY_STATUS_WAITING_FOR_SCHEDULE: Final = (
    f"component.{DOMAIN}.common.status_waiting_for_schedule"
)
TRANSLATION_KEY_STATUS_EMERGENCY_SHUTDOWNS: Final = (
    f"component.{DOMAIN}.common.status_emergency_shutdowns"
)
# Text fallbacks
PLANNED_OUTAGE_TEXT_FALLBACK: Final = "Outage"
PROBABLE_OUTAGE_TEXT_FALLBACK: Final = "Probable Outage"
STATUS_NO_OUTAGES_TEXT_FALLBACK: Final = "No Outages"
STATUS_SCHEDULE_APPLIES_TEXT_FALLBACK: Final = "Schedule Applies"
STATUS_WAITING_FOR_SCHEDULE_TEXT_FALLBACK: Final = "Waiting for Schedule"
STATUS_EMERGENCY_SHUTDOWNS_TEXT_FALLBACK: Final = "Emergency Shutdowns"
