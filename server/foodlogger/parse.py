from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any

from foodlogger.lexicon import NUTRIENT_KEYS, find_food
from foodlogger.schema import MEALS, normalize_entry

MEAL_PATTERNS = [
    (re.compile(r"\bзавтрак", re.I), "Завтрак"),
    (re.compile(r"\bобед", re.I), "Обед"),
    (re.compile(r"\bужин", re.I), "Ужин"),
    (re.compile(r"\bперекус", re.I), "Перекус"),
    (re.compile(r"\bтрениров", re.I), "Тренировка"),
]

QTY_WORDS = {
    "один": 1, "одна": 1, "одно": 1, "одну": 1,
    "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5,
    "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10,
    "пол": 0.5, "половина": 0.5, "половину": 0.5,
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3,
}

SPLIT_RE = re.compile(r"\s*(?:,|;|\bи\b|\bплюс\b|\band\b|\+)\s*", re.I)
GRAM_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(кг|kg|г|гр|g|грамм(?:а|ов)?)\b", re.I)
ML_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(мл|ml|миллилитр)", re.I)
NUM_RE = re.compile(r"\b(\d+(?:[.,]\d+)?)\b")
HEBREW_RE = re.compile(r"[\u0590-\u05FF]")


def infer_meal(transcript: str, when: datetime) -> str:
    for pattern, meal in MEAL_PATTERNS:
        if pattern.search(transcript):
            return meal
    hour = when.hour
    if 5 <= hour < 11:
        return "Завтрак"
    if 11 <= hour < 16:
        return "Обед"
    if 16 <= hour < 22:
        return "Ужин"
    return "Перекус"


def _to_float(text: str) -> float:
    return float(text.replace(",", "."))


def _quantity_and_grams(chunk: str, food: dict) -> tuple[float, float | None, str]:
    grams_match = GRAM_RE.search(chunk)
    if grams_match:
        amount = _to_float(grams_match.group(1))
        unit = grams_match.group(2).lower()
        grams = amount * 1000 if unit in ("кг", "kg") else amount
        portion = f"{int(grams) if grams == int(grams) else grams} г"
        return 1.0, grams, portion

    ml_match = ML_RE.search(chunk)
    if ml_match:
        ml = _to_float(ml_match.group(1))
        portion = f"{int(ml) if ml == int(ml) else ml} мл"
        return 1.0, ml, portion

    qty = None
    num = NUM_RE.search(chunk)
    if num:
        qty = _to_float(num.group(1))
    else:
        for word, value in QTY_WORDS.items():
            if re.search(rf"\b{re.escape(word)}\b", chunk, re.I):
                qty = float(value)
                break
    if qty is None:
        qty = 1.0

    if food["unit"] == "piece":
        portion = f"{int(qty) if qty == int(qty) else qty} шт"
        grams = food["grams"] * qty
        return qty, grams, portion

    grams = food["grams"] * qty
    unit = "мл" if food["unit"] == "ml" else "г"
    portion = f"{int(grams) if grams == int(grams) else grams} {unit}"
    return qty, grams, portion


def _scale(food: dict, qty: float, grams: float | None) -> dict[str, float]:
    nutrients = {}
    per = food["per"]
    if per == "piece":
        factor = qty
    elif grams is None:
        factor = food["grams"] / 100.0
    else:
        factor = grams / 100.0
    for key in NUTRIENT_KEYS:
        nutrients[key] = round(float(food.get(key, 0) or 0) * factor, 2)
    return nutrients


def _split_items(transcript: str) -> list[str]:
    cleaned = transcript.strip()
    cleaned = re.sub(r"^(я\s+)?(съел[аи]?|ел[аи]?|выпил[аи]?|поел[аи]?)\s+", "", cleaned, flags=re.I)
    parts = [p.strip(" .") for p in SPLIT_RE.split(cleaned) if p.strip(" .")]
    return parts or [cleaned]


def parse_with_rules(transcript: str, when: datetime, start_row: int = 1) -> list[dict[str, Any]]:
    meal = infer_meal(transcript, when)
    date = when.strftime("%Y-%m-%d")
    entries: list[dict[str, Any]] = []
    row = start_row
    unmatched: list[str] = []

    for chunk in _split_items(transcript):
        food = find_food(chunk)
        if food is None:
            unmatched.append(chunk)
            continue
        qty, grams, portion = _quantity_and_grams(chunk, food)
        nutrients = _scale(food, qty, grams)
        product = food["names"][0]
        # Prefer a name that actually appeared, keeping Hebrew/Russian as spoken.
        for name in food["names"]:
            if name.lower() in chunk.lower():
                product = name
                break
        entry = normalize_entry({
            "date": date,
            "meal": meal,
            "product": product,
            "portion": portion,
            **nutrients,
            "note": "",
            "row": row,
            "dayType": "",
            "source": "garmin-voice",
        })
        entries.append(entry)
        row += 1

    if unmatched and not entries:
        return [flagged_entry(transcript, when, meal, start_row)]

    if unmatched:
        extra = flagged_entry(" ".join(unmatched), when, meal, row)
        extra["note"] = "needsEstimate: leftover words from voice log"
        entries.append(extra)
    return entries


def flagged_entry(transcript: str, when: datetime, meal: str | None = None, row: int = 1) -> dict[str, Any]:
    meal = meal or infer_meal(transcript, when)
    note = "needsEstimate: could not estimate nutrition from transcript"
    if HEBREW_RE.search(transcript):
        note += "; contains Hebrew food names"
    return normalize_entry({
        "date": when.strftime("%Y-%m-%d"),
        "meal": meal if meal in MEALS else "Перекус",
        "product": transcript.strip()[:120] or "voice log",
        "portion": "",
        "note": note,
        "row": row,
        "dayType": "",
        "source": "garmin-voice",
    })


def parse_with_openai(transcript: str, when: datetime, api_key: str, model: str, start_row: int) -> list[dict[str, Any]] | None:
    prompt = {
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "Convert a food voice log into JSON {\"entries\":[...]}. "
                    "Each entry must use keys: date, meal, product, portion, kcal, protein, "
                    "carbs, fat, satFat, fiber, na, k, ca, mg, fe, zn, vitC, vitD, b12, folate, "
                    "omega3, chol, note, row, dayType, source. "
                    "meal is one of Завтрак, Обед, Ужин, Перекус, Тренировка. "
                    "Estimate nutrients when reasonable; otherwise set numeric fields to null "
                    "and put needsEstimate in note. Keep Hebrew product names. "
                    f"date must be {when.strftime('%Y-%m-%d')}. source must be garmin-voice."
                ),
            },
            {"role": "user", "content": transcript},
        ],
    }
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(prompt).encode(),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            payload = json.loads(resp.read().decode())
        content = payload["choices"][0]["message"]["content"]
        data = json.loads(content)
        entries = []
        for i, raw in enumerate(data.get("entries") or []):
            raw = dict(raw)
            raw.setdefault("row", start_row + i)
            raw.setdefault("date", when.strftime("%Y-%m-%d"))
            raw.setdefault("source", "garmin-voice")
            entries.append(normalize_entry(raw))
        return entries or None
    except (urllib.error.URLError, KeyError, json.JSONDecodeError, TimeoutError, IndexError):
        return None


def parse_transcript(
    transcript: str,
    when: datetime,
    *,
    parser: str = "rules",
    api_key: str = "",
    model: str = "gpt-4o-mini",
    start_row: int = 1,
) -> list[dict[str, Any]]:
    text = (transcript or "").strip()
    if not text:
        return [flagged_entry("(empty transcript)", when, row=start_row)]
    if parser == "openai" and api_key:
        parsed = parse_with_openai(text, when, api_key, model, start_row)
        if parsed:
            return parsed
    return parse_with_rules(text, when, start_row)


def confirmation_line(entries: list[dict[str, Any]], transcript: str) -> str:
    if not entries:
        return "Saved"
    if all("needsEstimate" in str(e.get("note") or "") for e in entries):
        short = transcript.strip()
        return (short[:28] + "…") if len(short) > 28 else (short or "Saved, estimate later")
    parts = []
    for entry in entries:
        product = str(entry.get("product") or "").strip()
        portion = str(entry.get("portion") or "").strip()
        if product:
            parts.append(f"{portion} {product}".strip() if portion else product)
    line = ", ".join(parts) if parts else "Saved"
    return line[:40]
