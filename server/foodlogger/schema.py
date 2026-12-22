from __future__ import annotations

from typing import Any

FOOD_FIELDS = [
    "date",
    "meal",
    "product",
    "portion",
    "kcal",
    "protein",
    "carbs",
    "fat",
    "satFat",
    "fiber",
    "na",
    "k",
    "ca",
    "mg",
    "fe",
    "zn",
    "vitC",
    "vitD",
    "b12",
    "folate",
    "omega3",
    "chol",
    "note",
    "row",
    "dayType",
    "source",
]

MEALS = ("Завтрак", "Обед", "Ужин", "Перекус", "Тренировка")


def empty_entry() -> dict[str, Any]:
    entry = {key: None for key in FOOD_FIELDS}
    entry["note"] = ""
    entry["dayType"] = ""
    entry["source"] = "garmin-voice"
    return entry


def normalize_entry(raw: dict[str, Any]) -> dict[str, Any]:
    entry = empty_entry()
    for key in FOOD_FIELDS:
        if key in raw:
            entry[key] = raw[key]
    if entry["source"] in (None, ""):
        entry["source"] = "garmin-voice"
    if entry["note"] is None:
        entry["note"] = ""
    if entry["dayType"] is None:
        entry["dayType"] = ""
    return entry


def is_complete_format(entry: dict[str, Any]) -> bool:
    return all(key in entry for key in FOOD_FIELDS)
