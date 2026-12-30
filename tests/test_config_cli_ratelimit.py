import pytest
from conftest import DB_HOST, DB_USER, DB_PASS, ROOT


def _app(database, **over):
    from app import create_app
    cfg = {"TESTING": True, "SECRET_KEY": "t" * 40, "JWT_SECRET_KEY": "j" * 40, "DB_HOST": DB_HOST, "DB_USER": DB_USER,
           "DB_PASSWORD": DB_PASS, "DB_NAME": database, "RATELIMIT_ENABLED": True, "AUTH_RATE_LIMIT": "100000 per minute", "UPLOAD_FOLDER": str(ROOT / "uploads" / "_test")}
    cfg.update(over)
    return create_app(cfg)


def test_rate_limit_on_login(app, world):
    from app.extensions import limiter
    old = app.config["AUTH_RATE_LIMIT"]
    app.config["AUTH_RATE_LIMIT"] = "3 per minute"
    limiter.reset()
    try:
        c = app.test_client()
        codes = [c.post("/api/v1/auth/login", json={"identifier": "ghost", "password": "x"}).status_code for _ in range(5)]
        assert codes[:3] == [401, 401, 401] and codes[3] == 429 and codes[4] == 429
        assert c.post("/api/v1/auth/login", json={"identifier": "ghost", "password": "x"}).get_json()["success"] is False
        # /refresh has its own counter with the same limit: 3 attempts allowed (401 = bad token), then 429
        rc = [c.post("/api/v1/auth/refresh", json={"refresh_token": "x"}).status_code for _ in range(4)]
        assert rc == [401, 401, 401, 429]
    finally:
        app.config["AUTH_RATE_LIMIT"] = old
        limiter.reset()


def test_unsafe_production_config_is_rejected(monkeypatch):
    from app.config import build_config, validate_config
    monkeypatch.setenv("FLASK_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "change-me")
    monkeypatch.setenv("JWT_SECRET_KEY", "short")
    monkeypatch.setenv("DB_USER", "")
    with pytest.raises(RuntimeError) as e:
        validate_config(build_config())
    msg = str(e.value)
    assert "SECRET_KEY" in msg and "JWT_SECRET_KEY" in msg and "DB_USER" in msg and "CORS_ORIGINS" in msg


def test_create_owner_cli(database):
    app = _app(database)
    runner = app.test_cli_runner()
    ok = runner.invoke(args=["create-owner", "--full-name", "Jane Farmer", "--username", "jane", "--email", "jane@example.com",
                             "--password", "Str0ng!Passw0rd", "--password", "Str0ng!Passw0rd"])
    assert ok.exit_code == 0 and "Owner created" in ok.output
    c = app.test_client()
    r = c.post("/api/v1/auth/login", json={"identifier": "jane", "password": "Str0ng!Passw0rd"})
    assert r.status_code == 200 and r.get_json()["data"]["user"]["role"] == "OWNER"
    dup = runner.invoke(args=["create-owner", "--full-name", "J", "--username", "jane", "--email", "x@example.com",
                              "--password", "Str0ng!Passw0rd", "--password", "Str0ng!Passw0rd"])
    assert dup.exit_code != 0
    weak = runner.invoke(args=["create-owner", "--full-name", "J2", "--username", "jane2", "--email", "j2@example.com",
                               "--password", "weak", "--password", "weak"])
    assert weak.exit_code != 0 and "password" in weak.output.lower()


def test_purge_command(database):
    r = _app(database).test_cli_runner().invoke(args=["purge-expired-tokens"])
    assert r.exit_code == 0 and "Purged" in r.output
