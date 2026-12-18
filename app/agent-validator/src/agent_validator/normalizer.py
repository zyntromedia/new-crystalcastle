# src/agent_validator/normalizer.py
from dataclasses import dataclass

from .schemas.input_models import ClaimValue, RegionalCandidate, StructuredClaim

_UNIT_ALIASES: dict[str, str] = {
    "d": "day",
    "day": "day",
    "days": "day",
    "h": "hour",
    "hr": "hour",
    "hrs": "hour",
    "hour": "hour",
    "hours": "hour",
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
    "pct": "percent",
    "%": "percent",
    "percent": "percent",
    "kg": "kilogram",
    "kgs": "kilogram",
    "kilogram": "kilogram",
    "kilograms": "kilogram",
    "lb": "pound",
    "lbs": "pound",
    "pound": "pound",
    "pounds": "pound",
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


@dataclass(frozen=True)
class NormalizedClaim:
    region: str
    jurisdiction: str
    candidate_id: str
    key: str
    value: ClaimValue
    unit: str | None
    currency: str | None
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

    return NormalizedClaim(
        region=candidate.region,
        jurisdiction=candidate.jurisdiction,
        candidate_id=candidate.candidate_id,
        key=norm_key,
        value=norm_value,
        unit=norm_unit,
        currency=norm_currency,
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
.
