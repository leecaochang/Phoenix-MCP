"""Select Home Assistant's validation engine (probatio) for a schema."""

from __future__ import annotations

import sys
from typing import Any

from homeassistant.helpers import config_validation as cv


def schema_engine(schema: Any = None) -> Any:
    """Return probatio, the engine that built the schema; refuse any other engine."""
    if schema is None:
        schema = cv.PLATFORM_SCHEMA
    if type(schema).__module__.startswith("probatio."):
        # The schema's own class already loaded the package, so this reads no files.
        return sys.modules["probatio"]
    raise TypeError("Unsupported Home Assistant validation engine")
