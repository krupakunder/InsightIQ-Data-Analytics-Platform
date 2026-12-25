import sqlite3
from pathlib import Path
from flask import g

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

def get_db(app):
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()

def init_db(app):
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(app.config["DATABASE"])
    db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    dashboard_columns = {
        row[1] for row in db.execute("PRAGMA table_info(user_dashboards)")
    }
    if "filters" not in dashboard_columns:
        db.execute(
            "ALTER TABLE user_dashboards ADD COLUMN filters TEXT NOT NULL DEFAULT '[]'"
        )
    if "format_config" not in dashboard_columns:
        db.execute(
            "ALTER TABLE user_dashboards ADD COLUMN format_config TEXT NOT NULL DEFAULT '{}'"
        )
    db.commit()
    db.close()