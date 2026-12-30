"""Flask CLI:  flask --app run create-owner   |   flask --app run purge-expired-tokens"""
import click
from werkzeug.security import generate_password_hash

from app.database.db_helpers import execute, fetch_one, new_uuid
from app.utils.responses import ValidationError
from app.utils.validators import validate, validate_password


def register_cli(app):
    @app.cli.command("create-owner")
    @click.option("--full-name", prompt=True)
    @click.option("--username", prompt=True)
    @click.option("--email", prompt=True)
    @click.option("--phone", default=None, help="e.g. +254712345678")
    @click.password_option()
    def create_owner(full_name, username, email, phone, password):
        """Create the first OWNER account (public registration does not exist)."""
        try:
            clean = validate({"full_name": full_name, "username": username, "email": email, "phone_number": phone}, {
                "full_name": {"type": "str", "required": True, "max": 150},
                "username": {"type": "username", "required": True},
                "email": {"type": "email", "required": True, "max": 190},
                "phone_number": {"type": "phone"},
            })
            validate_password(password, clean["username"], clean["email"])
        except ValidationError as e:
            raise click.ClickException("; ".join(f"{x['field']}: {x['message']}" for x in e.errors))
        if fetch_one("SELECT 1 AS x FROM users WHERE username = %s OR email = %s", (clean["username"], clean["email"])):
            raise click.ClickException("A user with that username or email already exists")
        role = fetch_one("SELECT role_id FROM roles WHERE role_name = 'OWNER'")
        if not role:
            raise click.ClickException("Roles are not seeded. Run database/seed_data.sql first")
        uid = new_uuid()
        execute("INSERT INTO users (user_id, full_name, username, email, phone_number, password_hash, role_id, account_status, must_change_password) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,'ACTIVE',0)",
                (uid, clean["full_name"], clean["username"], clean["email"], clean.get("phone_number"), generate_password_hash(password), role["role_id"]))
        click.echo(f"Owner created: {clean['username']} ({uid})")

    @app.cli.command("purge-expired-tokens")
    def purge_expired_tokens():
        """Delete expired blocklist entries and expired/revoked refresh tokens (schedule daily)."""
        a = execute("DELETE FROM token_blocklist WHERE expires_at < NOW()")
        b = execute("DELETE FROM refresh_tokens WHERE expires_at < NOW() - INTERVAL 1 DAY")
        c = execute("DELETE FROM password_reset_tokens WHERE expires_at < NOW() - INTERVAL 1 DAY")
        click.echo(f"Purged {a} blocklist, {b} refresh and {c} reset token rows")


def register_alert_cli(app):
    @app.cli.command("generate-alerts")
    def generate_alerts():
        """Create low-stock / expiring-input notifications (schedule daily, e.g. 06:00)."""
        from app.services.alert_service import generate_all_alerts
        r = generate_all_alerts()
        click.echo(f"Created {r['low_stock']} low-stock, {r['expiring']} expiry, {r['overdue_tasks']} overdue-task and {r['harvest_reminders']} harvest-reminder notifications")

    @app.cli.command("refresh-weather")
    def refresh_weather():
        """Refresh every active farm's weather from the provider and regenerate weather alerts (schedule every 6 hours)."""
        from app.services.weather_service import refresh_all_farms
        r = refresh_all_farms()
        click.echo(f"Weather refreshed for {r['refreshed']} farm(s), {r['failed']} failed, {r['alerts_created']} new alert(s)")
