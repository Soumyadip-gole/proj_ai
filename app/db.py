from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy import create_engine


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    database_url: PostgresDsn


def database_url():
    url = make_url(str(Settings().database_url))
    return url.set(drivername="postgresql+psycopg")


def engine():
    return create_engine(database_url(), pool_size=3, max_overflow=2)
