"""Tests for the translation files."""

import json
from pathlib import Path
import re
from typing import Any

import pytest

from custom_components.bosch_homecomfort.binary_sensor import BINARY_SENSORS
from custom_components.bosch_homecomfort.sensor import SENSORS

FOLDER = Path(__file__).parents[1] / "custom_components/bosch_homecomfort/translations"


def _load(language: str) -> dict[str, Any]:
    return json.loads((FOLDER / f"{language}.json").read_text(encoding="utf-8"))


def _flatten(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    result = {}
    for key, value in data.items():
        if isinstance(value, dict):
            result |= _flatten(value, f"{prefix}{key}.")
        else:
            result[f"{prefix}{key}"] = value
    return result


@pytest.mark.parametrize(
    "language", [path.stem for path in FOLDER.glob("*.json") if path.stem != "en"]
)
def test_complete(language: str) -> None:
    """Every language has the same texts and placeholders as English."""
    english, other = _flatten(_load("en")), _flatten(_load(language))
    assert english.keys() == other.keys()
    for key, text in english.items():
        assert other[key].strip()
        placeholder = r"\{\w+\}"
        assert set(re.findall(placeholder, text)) == set(
            re.findall(placeholder, other[key])
        ), key


def test_entities_are_translated() -> None:
    """Every entity and every option has a text."""
    entities = _load("en")["entity"]
    assert entities["sensor"].keys() == {item.key for item in SENSORS}
    assert entities["binary_sensor"].keys() == {item.key for item in BINARY_SENSORS}
    for item in SENSORS:
        if item.options:
            assert set(entities["sensor"][item.key]["state"]) == set(item.options)
