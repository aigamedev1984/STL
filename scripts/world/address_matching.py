from __future__ import annotations

import hashlib
import re
from typing import Any


DIRECTIONAL = {
    "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W",
    "NORTHEAST": "NE", "NORTHWEST": "NW", "SOUTHEAST": "SE", "SOUTHWEST": "SW",
}
STREET_TYPES = {
    "STREET": "ST", "AVENUE": "AVE", "AV": "AVE", "BOULEVARD": "BLVD",
    "ROAD": "RD", "DRIVE": "DR", "LANE": "LN", "COURT": "CT",
    "PLACE": "PL", "PARKWAY": "PKWY", "HIGHWAY": "HWY", "CIRCLE": "CIR",
    "TERRACE": "TER", "TRAIL": "TRL", "ALLEY": "ALY", "EXPRESSWAY": "EXPY",
    "FREEWAY": "FWY", "PLAZA": "PLZ", "SQUARE": "SQ", "CENTER": "CTR",
    "CENTRE": "CTR", "TURNPIKE": "TPKE", "PASS": "PASS", "WAY": "WAY",
}
UNIT_MARKERS = {"APT", "APARTMENT", "UNIT", "SUITE", "STE", "FL", "FLOOR", "ROOM", "RM"}


def _tokens(value: Any) -> list[str]:
    if value is None:
        return []
    return re.findall(r"[A-Z0-9]+", str(value).upper())


def normalize_house_number(value: Any) -> str | None:
    tokens = _tokens(value)
    if not tokens:
        return None
    number = "".join(tokens)
    return number or None


def normalize_street(value: Any) -> str | None:
    tokens = _tokens(value)
    if not tokens:
        return None
    normalized = [DIRECTIONAL.get(token, STREET_TYPES.get(token, token)) for token in tokens]
    return " ".join(normalized)


def normalize_unit(value: Any) -> str | None:
    tokens = _tokens(value)
    while tokens and tokens[0] in UNIT_MARKERS:
        tokens.pop(0)
    unit = "".join(tokens)
    return unit or None


def address_match_keys(number: Any, street: Any, unit: Any = None) -> dict[str, str] | None:
    normalized_number = normalize_house_number(number)
    normalized_street = normalize_street(street)
    if not normalized_number or not normalized_street:
        return None
    base = f"{normalized_number}|{normalized_street}"
    result = {"base": hashlib.sha256(base.encode("utf-8")).hexdigest()}
    normalized_unit = normalize_unit(unit)
    if normalized_unit:
        result["unit"] = hashlib.sha256(f"{base}|{normalized_unit}".encode("utf-8")).hexdigest()
    return result


def parse_site_address(value: Any, unit: Any = None) -> dict[str, str] | None:
    if value is None:
        return None
    # City parcel and place free-form addresses normally put the street address first.
    first_part = str(value).split(",", 1)[0].strip()
    parsed_unit = unit
    unit_match = re.search(
        r"(?:\bAPT\b|\bAPARTMENT\b|\bUNIT\b|\bSUITE\b|\bSTE\b|\bFL\b|\bFLOOR\b|#)\s*([A-Z0-9-]+)\s*$",
        first_part,
        flags=re.IGNORECASE,
    )
    if unit_match:
        parsed_unit = parsed_unit or unit_match.group(1)
        first_part = first_part[:unit_match.start()].strip()
    match = re.match(r"^\s*(\d+[A-Z]?(?:-\d+[A-Z]?)?)\s+(.+?)\s*$", first_part, flags=re.IGNORECASE)
    if not match:
        return None
    return address_match_keys(match.group(1), match.group(2), parsed_unit)


def address_match_keys_from_osm_tags(tags: dict[str, Any]) -> dict[str, str] | None:
    number = tags.get("addr:housenumber")
    street = tags.get("addr:street")
    unit = tags.get("addr:unit") or tags.get("addr:flat") or tags.get("addr:apartment")
    return address_match_keys(number, street, unit)
