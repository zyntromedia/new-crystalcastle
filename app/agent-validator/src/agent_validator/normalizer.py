# src/agent_validator/normalizer.py
from dataclasses import dataclass

from .schemas.input_models import ClaimValue, RegionalCandidate, StructuredClaim

_UNIT_ALIASES: dict[str, str] = {
    # Duration
    "s": "second",
    "sec": "second",
    "secs": "second",
    "second": "second",
    "seconds": "second",
    "min": "minute",
    "mins": "minute",
    "minute": "minute",
    "minutes": "minute",
    "h": "hour",
    "hr": "hour",
    "hrs": "hour",
    "hour": "hour",
    "hours": "hour",
    "d": "day",
    "day": "day",
    "days": "day",
    "w": "week",
    "wk": "week",
    "wks": "week",
    "week": "week",
    "weeks": "week",
    "m": "month",
    "mo": "month",
    "mos": "month",
    "month": "month",
    "months": "month",
    "y": "year",
    "yr": "year",
    "yrs": "year",
    "year": "year",
    "years": "year",
    # Mass
    "mg": "milligram",
    "milligram": "milligram",
    "milligrams": "milligram",
    "g": "gram",
    "gram": "gram",
    "grams": "gram",
    "kg": "kilogram",
    "kgs": "kilogram",
    "kilogram": "kilogram",
    "kilograms": "kilogram",
    "oz": "ounce",
    "ounce": "ounce",
    "ounces": "ounce",
    "lb": "pound",
    "lbs": "pound",
    "pound": "pound",
    "pounds": "pound",
    # Percentage / count-like
    "pct": "percent",
    "%": "percent",
    "percent": "percent",
}

# (dimension, base_unit, multiplier_to_base_unit)
_UNIT_CONVERSIONS: dict[str, tuple[str, str, float]] = {
    # Time -> base "second"
    "second": ("duration", "second", 1.0),
    "minute": ("duration", "second", 60.0),
    "hour": ("duration", "second", 3600.0),
    "day": ("duration", "second", 86400.0),
    "week": ("duration", "second", 604800.0),
    "month": ("duration", "second", 2592000.0),  # 30 * 86400
    "year": ("duration", "second", 31536000.0),  # 365 * 86400
    # Mass -> base "gram"
    "milligram": ("mass", "gram", 0.001),
    "gram": ("mass", "gram", 1.0),
    "kilogram": ("mass", "gram", 1000.0),
    "ounce": ("mass", "gram", 28.349523125),
    "pound": ("mass", "gram", 453.59237),
}

_CURRENCY_ALIASES: dict[str, str] = {
    "thb": "THB",
    "฿": "THB",
    "baht": "THB",
    "sgd": "SGD",
    "s$": "SGD",
    "usd": "USD",
    "$": "USD",
    "eur": "EUR",
    "€": "EUR",
    "gbp": "GBP",
    "£": "GBP",
}


def normalize_claim_key(key: str) -> str:
    cleaned = "_".join(key.strip().lower().replace("-", "_").split())
    while "__" in cleaned:
        cleaned = cleaned.replace("__", "_")
    return cleaned


def normalize_unit(unit: str | None) -> str | None:
    if unit is None:
        return None
    token = unit.strip().lower()
    if not token:
        return None
    return _UNIT_ALIASES.get(token, token)


def normalize_currency(currency: str | None) -> str | None:
    if currency is None:
        return None
    token = currency.strip().lower()
    if not token:
        return None
    return _CURRENCY_ALIASES.get(token, currency.strip().upper())


def convert_quantity(
    value: ClaimValue,
    unit: str | None,
) -> tuple[ClaimValue, str | None, str | None]:
    """Convert numeric values into a canonical dimension base unit when supported.

    Returns:
        (comparable_value, dimension, canonical_base_unit)
    """
    if unit is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return value, None, None

    spec = _UNIT_CONVERSIONS.get(unit)
    if spec is None:
        return value, None, None

    dimension, base_unit, factor = spec
    converted = round(float(value) * factor, 9)
    return converted, dimension, base_unit


@dataclass(frozen=True)
class NormalizedClaim:
    region: str
    jurisdiction: str
    candidate_id: str
    key: str
    value: ClaimValue
    unit: str | None
    currency: str | None
    dimension: str | None
    canonical_value: ClaimValue
    canonical_unit: str | None
    raw_value: ClaimValue
    raw_unit: str | None
    raw_currency: str | None


def normalize_claim(candidate: RegionalCandidate, claim: StructuredClaim) -> NormalizedClaim:
    norm_key = normalize_claim_key(claim.key)
    norm_unit = normalize_unit(claim.unit)
    norm_currency = normalize_currency(claim.currency)

    norm_value: ClaimValue = claim.value
    if isinstance(claim.value, str):
        norm_value = " ".join(claim.value.strip().lower().split())

    canonical_value, dimension, canonical_unit = convert_quantity(norm_value, norm_unit)

    return NormalizedClaim(
        region=candidate.region,
        jurisdiction=candidate.jurisdiction,
        candidate_id=candidate.candidate_id,
        key=norm_key,
        value=norm_value,
        unit=norm_unit,
        currency=norm_currency,
        dimension=dimension,
        canonical_value=canonical_value,
        canonical_unit=canonical_unit,
        raw_value=claim.value,
        raw_unit=claim.unit,
        raw_currency=claim.currency,
    )


def normalize_candidate_claims(
    candidates: list[RegionalCandidate],
) -> dict[str, list[NormalizedClaim]]:
    """Group normalized claims by canonical claim key across all regional candidates."""
    grouped: dict[str, list[NormalizedClaim]] = {}
    for candidate in candidates:
        for claim in candidate.structured_claims:
            norm = normalize_claim(candidate, claim)
            grouped.setdefault(norm.key, []).append(norm)
    return grouped
