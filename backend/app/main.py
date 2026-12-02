import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import create_database_engine
from app.auth import validate_signing_key
from app.routes import router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.auth_secret_key = validate_signing_key()
    app.state.engine = create_database_engine()
    try:
        yield
    finally:
        app.state.engine.dispose()


app = FastAPI(title="FlightCareer API", version="0.1.0", lifespan=lifespan)
app.include_router(router)


@app.get("/health")
def health(request: Request) -> dict[str, str]:
    try:
        with request.app.state.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.exception("Database health check failed")
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ok"}
