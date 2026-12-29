"""Run the tests on Home Assistant 2026.11 and newer.

pytest-homeassistant-custom-component 0.13.375 is made for Home Assistant
2026.10. This script bridges the two differences that keep it from starting.
Once a newer version of the package is out, plain pytest is enough again.
"""

import sys

# Home Assistant has to be imported before anything imports httpx, which the
# test package does too early.
import homeassistant  # noqa: F401  # isort: skip
import pytest

from homeassistant.components import logger

if not hasattr(logger, "_clear_logger_overwrites"):
    # Only used by tests that change log levels, which these do not.
    logger._clear_logger_overwrites = lambda hass: None  # type: ignore[attr-defined]

if __name__ == "__main__":
    sys.exit(pytest.main(sys.argv[1:]))
