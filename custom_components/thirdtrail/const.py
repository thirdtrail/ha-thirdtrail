"""Constants for Thirdtrail Tides."""

from datetime import timedelta

DOMAIN = "thirdtrail"

# One config entry is one API key. Each place is a sub-entry of it, so other
# kinds of place (sun, solar) can be added later without a second integration.
SUBENTRY_TIDES = "tide_location"
CONF_HEIGHT_OFFSET = "height_offset"

# Two days is what the free plan returns per request, so it works on every plan.
CHUNK_DAYS = 2
KEEP_DAYS = 14
STEP_SECONDS = 1800

# While the first two weeks fill up: one chunk (two calls) a minute per key. The
# free plan allows ten calls a minute.
FILL_INTERVAL = timedelta(seconds=60)
RETRY_INTERVAL = timedelta(hours=1)
RETRY_WITHOUT_TIDES = timedelta(minutes=5)
