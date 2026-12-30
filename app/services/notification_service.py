"""Outbound messages. E-mail via SMTP when MAIL_HOST is configured; otherwise nothing leaves the server
(development logs a notice, tests capture messages in app.extensions['outbox']). SMS / WhatsApp can be added as more
functions here later - the rest of the code only calls deliver_*()."""
import logging
import smtplib
from email.message import EmailMessage

from flask import current_app

log = logging.getLogger("fms.mail")


def send_email(to, subject, body):
    cfg = current_app.config
    if cfg.get("TESTING"):
        current_app.extensions.setdefault("outbox", []).append({"to": to, "subject": subject, "body": body})
        return True
    if not cfg["MAIL_HOST"]:
        log.warning("MAIL_HOST is not configured: e-mail '%s' to %s was NOT sent", subject, to)
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg["MAIL_FROM"], to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(cfg["MAIL_HOST"], cfg["MAIL_PORT"], timeout=15) as smtp:
            if cfg["MAIL_USE_TLS"]:
                smtp.starttls()
            if cfg["MAIL_USER"]:
                smtp.login(cfg["MAIL_USER"], cfg["MAIL_PASSWORD"])
            smtp.send_message(msg)
        return True
    except Exception:                        # never fail the API call (or leak SMTP details) because mail is down
        log.exception("Could not send e-mail to %s", to)
        return False


def deliver_password_reset(user, token):
    cfg = current_app.config
    link = f"{cfg['FRONTEND_RESET_URL']}?token={token}"
    body = (f"Hello {user['full_name']},\n\nA password reset was requested for your farm management account.\n"
            f"Open this link within {cfg['PASSWORD_RESET_TTL_MINUTES']} minutes to choose a new password:\n{link}\n\n"
            "If you did not request this, ignore this message - your password has not changed.")
    return send_email(user["email"], "Reset your Farm Management password", body)


# ------------------------------------------------------------------ in-app notifications (e-mail/SMS/WhatsApp can be layered on via notification_deliveries)
def notify_farm_roles(farm_id, role_names, notification_type, title, message, priority="NORMAL",
                      related_entity=None, related_id=None, exclude_user_id=None):
    """Create an in-app notification for every ACTIVE user holding one of `role_names` on the farm
    (the farm owner counts as OWNER). Runs inside the caller's transaction."""
    from app.database.db_helpers import execute, fetch_all, new_uuid
    rows = fetch_all(
        "SELECT DISTINCT u.user_id FROM users u JOIN roles r ON r.role_id = u.role_id WHERE u.account_status = 'ACTIVE' AND u.deleted_at IS NULL AND ("
        "  (u.user_id IN (SELECT fu.user_id FROM farm_users fu WHERE fu.farm_id = %s AND fu.status = 'ACTIVE') AND r.role_name IN %s)"
        "  OR (u.user_id = (SELECT owner_user_id FROM farms WHERE farm_id = %s) AND 'OWNER' IN %s))",
        (farm_id, tuple(role_names), farm_id, tuple(role_names)))
    ids = [r["user_id"] for r in rows if r["user_id"] != exclude_user_id]
    return notify_users(ids, farm_id, notification_type, title, message, priority, related_entity, related_id)


def notify_users(user_ids, farm_id, notification_type, title, message, priority="NORMAL", related_entity=None, related_id=None):
    from app.database.db_helpers import execute, new_uuid
    for uid in user_ids:
        nid = new_uuid()
        execute("INSERT INTO notifications (notification_id, user_id, farm_id, notification_type, title, message, priority, related_entity, related_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)", (nid, uid, farm_id, notification_type, title[:180], message, priority, related_entity, related_id))
        execute("INSERT INTO notification_deliveries (notification_id, channel, status, sent_at) VALUES (%s,'IN_APP','SENT',NOW())", (nid,))
    return len(user_ids)
