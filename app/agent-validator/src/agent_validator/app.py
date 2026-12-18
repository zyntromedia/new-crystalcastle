# src/agent_validator/app.py
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .api.exceptions import register_exception_handlers
from .api.router import router as validations_router
from .engine import CrossRegionValidatorEngine


def create_app(
    engine: CrossRegionValidatorEngine,
    audit_repository: object,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.validator_engine = engine
        app.state.audit_repository = audit_repository
        yield

    app = FastAPI(
        title="Cross-Region Validator API",
        version="1.0.0",
        lifespan=lifespan,
    )
    register_exception_handlers(app)
    app.include_router(validations_router)
    return app
