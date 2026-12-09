import pytest
from pydantic import ValidationError

from nfj.db import DatabaseSettings, get_engine, load_settings


def write_env(tmp_path, text):
    path = tmp_path / ".env"
    path.write_text(text, encoding="utf-8")
    return path


def test_password_from_env_file_and_compose_defaults(tmp_path):
    env_path = write_env(tmp_path, "POSTGRES_PASSWORD=from-file\n")

    settings = load_settings(env_path, environ={})

    assert settings.password.get_secret_value() == "from-file"
    assert (settings.user, settings.host, settings.port, settings.database) == (
        "analyst",
        "127.0.0.1",
        5432,
        "job_market",
    )


def test_environment_variables_override_env_file(tmp_path):
    env_path = write_env(tmp_path, "POSTGRES_PASSWORD=from-file\nPOSTGRES_PORT=5432\n")

    settings = load_settings(
        env_path, environ={"POSTGRES_PASSWORD": "from-environment", "POSTGRES_PORT": "6543"}
    )

    assert settings.password.get_secret_value() == "from-environment"
    assert settings.port == 6543


def test_dollar_sign_in_password_is_kept(tmp_path):
    env_path = write_env(tmp_path, "POSTGRES_PASSWORD=pa$$word\n")

    assert load_settings(env_path, environ={}).password.get_secret_value() == "pa$$word"


def test_missing_password_gives_clear_error(tmp_path):
    with pytest.raises(RuntimeError, match="POSTGRES_PASSWORD"):
        load_settings(tmp_path / "missing.env", environ={})


@pytest.mark.parametrize("port", [0, 70000])
def test_port_outside_valid_range_is_rejected(port):
    with pytest.raises(ValidationError):
        DatabaseSettings(password="secret", port=port)


def test_password_is_hidden_when_printed():
    settings = DatabaseSettings(password="secret")

    assert "secret" not in repr(settings)
    assert "secret" not in str(settings)


def test_engine_points_at_configured_database_without_showing_password():
    settings = DatabaseSettings(password="secret", host="db.local", port=6543, database="jobs")

    engine = get_engine(settings)

    assert (engine.url.host, engine.url.port, engine.url.database) == ("db.local", 6543, "jobs")
    assert engine.url.drivername == "postgresql+psycopg"
    assert "secret" not in str(engine.url)
    engine.dispose()
