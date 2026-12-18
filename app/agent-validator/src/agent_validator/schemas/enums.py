# src/agent_validator/schemas/enums.py
from enum import StrEnum


class Channel(StrEnum):
    WEB = "web"
    MOBILE = "mobile"
    CHAT = "chat"
    VOICE = "voice"
    API = "api"
    EMAIL = "email"
    OTHER = "other"


class RiskTier(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    REGULATED = "regulated"


class LocalizationDriftType(StrEnum):
    LANGUAGE = "language"
    CURRENCY = "currency"
    DATE_TIME_FORMAT = "date_time_format"
    MEASUREMENT_UNITS = "measurement_units"
    CULTURAL_IDIOM = "cultural_idiom"
    STATUTORY_WORDING = "statutory_wording"


class SourceType(StrEnum):
    POLICY_KB = "policy_kb"
    REGULATION = "regulation"
    SOP = "sop"
    PRODUCT_SPEC = "product_spec"
    EXTERNAL_DOC = "external_doc"


class ValidationDomain(StrEnum):
    FACTUAL_CONSISTENCY = "factual_consistency"
    LANGUAGE_CONSISTENCY = "language_consistency"
    UNITS_AND_FORMATTING = "units_and_formatting"
    LOCAL_LAWS_AND_COMPLIANCE = "local_laws_and_compliance"
    CULTURAL_NORMS = "cultural_norms"


class CheckStatus(StrEnum):
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
    SKIPPED = "SKIPPED"


class DiscrepancyCategory(StrEnum):
    FACTUAL_CONTRADICTION = "factual_contradiction"
    NUMERICAL_OR_TERM_MISMATCH = "numerical_or_term_mismatch"
    COMPLIANCE_VIOLATION = "compliance_violation"
    MISSING_MANDATORY_DISCLOSURE = "missing_mandatory_disclosure"
    CULTURAL_INSENSITIVITY = "cultural_insensitivity"
    FORMATTING_OR_UNIT_DRIFT = "formatting_or_unit_drift"
    LANGUAGE_MISMATCH = "language_mismatch"


class Severity(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ValidationDecision(StrEnum):
    APPROVED = "APPROVED"
    APPROVED_WITH_LOCALIZATION = "APPROVED_WITH_LOCALIZATION"
    REVISED_AUTO = "REVISED_AUTO"
    ESCALATED_FOR_REVIEW = "ESCALATED_FOR_REVIEW"
    BLOCKED = "BLOCKED"


class ResolutionAction(StrEnum):
    AUTO_PASS = "AUTO_PASS"
    LOCALIZED_PASS = "LOCALIZED_PASS"
    GROUNDED_TO_AUTHORITATIVE_SOURCE = "GROUNDED_TO_AUTHORITATIVE_SOURCE"
    ROUTED_TO_HUMAN_REVIEWER = "ROUTED_TO_HUMAN_REVIEWER"
    REJECTED_AND_BLOCKED = "REJECTED_AND_BLOCKED"


class HashAlgorithm(StrEnum):
    SHA_256 = "SHA-256"
    SHA_512 = "SHA-512"
