import json
from pathlib import Path
from typing import Any

DATA_DIRECTORY = Path(__file__).parent / "data"


def _load(file_name: str) -> Any:
    with (DATA_DIRECTORY / file_name).open(encoding="utf-8") as file:
        return json.load(file)


MATERIALS: list[dict[str, Any]] = _load("materials.json")
COMMODITY_REFERENCE: list[dict[str, Any]] = _load("commodities.json")
SOURCES: dict[str, dict[str, str]] = _load("sources.json")


def find_commodity_reference(name: str) -> dict[str, Any] | None:
    normalized_name = name.strip().casefold()
    for record in COMMODITY_REFERENCE:
        names = [record["name"], *record.get("aliases", [])]
        if normalized_name in {value.strip().casefold() for value in names}:
            return record
    return None
