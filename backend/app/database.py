import os

from fastapi import Request
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session


def database_url() -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        database=os.environ["POSTGRES_DB"],
    )


def create_database_engine():
    return create_engine(database_url(), pool_pre_ping=True)


def get_session(request: Request):
    with Session(request.app.state.engine) as session:
        yield session
