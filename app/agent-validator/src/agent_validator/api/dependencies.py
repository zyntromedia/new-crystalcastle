# src/agent_validator/api/dependencies.py
from fastapi import Request

from ..audit import AuditRepository
from ..engine import CrossRegionValidatorEngine
from .exceptions import ValidatorDomainError


def get_validator_engine(request: Request) -> CrossRegionValidatorEngine:
    engine = getattr(request.app.state, "validator_engine", None)
    if engine is None:
        raise ValidatorDomainError(
            detail="CrossRegionValidatorEngine is not initialized on application state.",
            title="Service Misconfigured",
            status_code=503,
            error_code="ENGINE_UNINITIALIZED",
        )
    return engine


def get_audit_repository(request: Request) -> AuditRepository:
    repo = getattr(request.app.state, "audit_repository", None)
    if repo is None:
        raise ValidatorDomainError(
            detail="AuditRepository is not initialized on application state.",
            title="Service Misconfigured",
            status_code=503,
            error_code="AUDIT_REPO_UNINITIALIZED",
        )
    return repo

# src/agent_validator/api/dependencies.py (addition)
from ..postgres_audit_repo import AuditChainReader


def get_audit_chain_reader(request: Request) -> AuditChainReader:
    reader = getattr(request.app.state, "audit_chain_reader", None)
    if reader is None:
        reader = getattr(request.app.state, "audit_repository", None)
    if reader is None or not hasattr(reader, "list_chain_records"):
        raise ValidatorDomainError(
            detail="AuditChainReader is not initialized on application state.",
            title="Service Misconfigured",
            status_code=503,
            error_code="AUDIT_CHAIN_READER_UNINITIALIZED",
        )
    return reader
