"""PostgreSQL connection shared by notebooks and scripts.

Settings come from environment variables first and then from the project's
``.env`` file, using the same names as ``compose.yaml``. Only the password is
required; the other settings default to the Docker Compose database.
"""

import os
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine

from .config import PROJECT_ROOT

ENV_PATH = PROJECT_ROOT / ".env"
CONNECT_TIMEOUT_SECONDS = 10

# Setting name -> environment variable name (as in compose.yaml).
ENV_NAMES = {
    "user": "POSTGRES_USER",
    "password": "POSTGRES_PASSWORD",
    "host": "POSTGRES_HOST",
    "port": "POSTGRES_PORT",
    "database": "POSTGRES_DB",
}


class DatabaseSettings(BaseModel):
    """Validated connection settings. The password is hidden when printed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    user: str = Field(default="analyst", min_length=1)
    password: SecretStr = Field(min_length=1)
    host: str = Field(default="127.0.0.1", min_length=1)
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = Field(default="job_market", min_length=1)

    def url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.user,
            password=self.password.get_secret_value(),
            host=self.host,
            port=self.port,
            database=self.database,
        )


def load_settings(
    env_path: Path = ENV_PATH, environ: Mapping[str, str] | None = None
) -> DatabaseSettings:
    """Read settings from environment variables, then from the .env file."""
    environ = os.environ if environ is None else environ
    # interpolate=False keeps literal "$" characters in passwords unchanged.
    file_values = dotenv_values(env_path, interpolate=False) if env_path.exists() else {}
    values = {}
    for field, name in ENV_NAMES.items():
        value = environ.get(name) or file_values.get(name)
        if value:
            values[field] = value
    if "password" not in values:
        raise RuntimeError(
            f"Set POSTGRES_PASSWORD in {env_path} (see .env.example) before connecting."
        )
    return DatabaseSettings.model_validate(values)


def get_engine(settings: DatabaseSettings | None = None) -> Engine:
    """Return a SQLAlchemy engine; the connection opens on engine.connect()."""
    settings = load_settings() if settings is None else settings
    return create_engine(settings.url(), connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS})
