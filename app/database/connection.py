"""PyMySQL connection management: one connection per request, closed automatically."""
import pymysql
from pymysql.cursors import DictCursor
from flask import g, current_app


def _connect():
    c = current_app.config
    return pymysql.connect(
        host=c["DB_HOST"], port=c["DB_PORT"], user=c["DB_USER"], password=c["DB_PASSWORD"], database=c["DB_NAME"],
        charset="utf8mb4", cursorclass=DictCursor,
        autocommit=True,                      # explicit transactions use db_helpers.transaction()
        init_command=f"SET time_zone = '{c['DB_TIMEZONE']}', sql_mode = CONCAT(@@sql_mode, ',STRICT_ALL_TABLES')",
        connect_timeout=10, read_timeout=30, write_timeout=30,
    )


def get_db():
    if "db" not in g:
        g.db = _connect()
        g.tx_depth = 0
    return g.db


def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        try:
            if g.get("tx_depth", 0) > 0:
                db.rollback()                 # never leave a half-finished transaction behind
        finally:
            db.close()


def init_app(app):
    app.teardown_appcontext(close_db)
