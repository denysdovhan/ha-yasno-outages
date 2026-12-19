"""API constants for Yasno outages."""

from typing import Final
from zoneinfo import ZoneInfo

# Event names
EVENT_NAME_OUTAGE: Final = "Definite"
EVENT_NAME_NOT_PLANNED: Final = "NotPlanned"

# API Endpoints
REGIONS_ENDPOINT: Final = (
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/addresses/v2/regions"
)
PLANNED_OUTAGES_ENDPOINT: Final = "https://app.yasno.ua/api/blackout-service/public/shutdowns/regions/{region_id}/dsos/{dso_id}/planned-outages"
PROBABLE_OUTAGES_ENDPOINT: Final = (
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/probable-outages"
)
STREETS_ENDPOINT: Final = (
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/addresses/v2/streets"
)
HOUSES_ENDPOINT: Final = (
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/addresses/v2/houses"
)
GROUP_BY_ADDRESS_ENDPOINT: Final = (
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/addresses/v2/group"
)

# API params
API_PARAM_REGION_ID: Final = "regionId"
API_PARAM_DSO_ID: Final = "dsoId"
API_PARAM_QUERY: Final = "query"
API_PARAM_STREET_ID: Final = "streetId"
API_PARAM_HOUSE_ID: Final = "houseId"
API_HTTP_STATUS_NOT_FOUND: Final = 404

# API Status values
API_STATUS_NO_OUTAGES: Final = "NoOutages"
API_STATUS_SCHEDULE_APPLIES: Final = "ScheduleApplies"
API_STATUS_WAITING_FOR_SCHEDULE: Final = "WaitingForSchedule"
API_STATUS_EMERGENCY_SHUTDOWNS: Final = "EmergencyShutdowns"

# API Block names
API_KEY_TODAY: Final = "today"
API_KEY_TOMORROW: Final = "tomorrow"
API_KEY_STATUS: Final = "status"
API_KEY_DATE: Final = "date"
API_KEY_UPDATED_ON: Final = "updatedOn"

# Volynoblenergo (energy.volyn.ua) integration constants
VOLYN_REGION_ID: Final = 9001
VOLYN_PROVIDER_ID: Final = 9001
VOLYN_REGION_NAME: Final = "Волинська область"
VOLYN_PROVIDER_NAME: Final = "Волиньобленерго"
VOLYN_DEFAULT_GROUP: Final = "ГПВ"
VOLYN_FORM_URL: Final = (
    "https://energy.volyn.ua/spozhyvacham/perervy-u-elektropostachanni/"
    "hrafik-vidkliuchen/"
)
VOLYN_POST_URL: Final = f"{VOLYN_FORM_URL}pagephp.php"
VOLYN_INNETI_API_URL: Final = "https://api-voe-poweron.inneti.net/api/options"
VOLYN_INNETI_MEDIA_BASE: Final = "https://api-voe-poweron.inneti.net"
VOLYN_INNETI_IMAGE_TODAY_KEY: Final = "pw_gpv_image_today"
VOLYN_INNETI_IMAGE_TOMORROW_KEY: Final = "pw_gpv_image_tomorrow"

# Schedules are published in Ukrainian wall-clock time
UA_TZ: Final = ZoneInfo("Europe/Kyiv")
