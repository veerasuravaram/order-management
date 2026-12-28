"""First-run setup: folders, tables, roles and the first admin."""

import re
import uuid

from opentelemetry.sdk.trace import TracerProvider

from . import security
from .config import ConfigError, Settings
from .db import Db

ROLES = ("admin", "inventory_specialist")
USERNAME_PATTERN = r"^[A-Za-z0-9._-]{3,50}$"


def prepare(settings: Settings, provider: TracerProvider) -> None:
    (settings.data_dir / "uploads").mkdir(parents=True, exist_ok=True)
    db = Db(settings.data_dir / "app.db", provider)
    try:
        db.create_schema()
        for role in ROLES:
            db.execute(
                "INSERT INTO roles (id, name) VALUES (?, ?) ON CONFLICT (name) DO NOTHING",
                (str(uuid.uuid4()), role),
            )
        _create_first_admin(db, settings)
    finally:
        db.close()


def _create_first_admin(db: Db, settings: Settings) -> None:
    role = db.one("SELECT id FROM roles WHERE name = 'admin'")
    if db.one("SELECT 1 FROM users WHERE role_id = ? LIMIT 1", (role["id"],)):
        return
    username, password = settings.admin_username, settings.admin_password
    if not username or not password:
        raise ConfigError(
            "There is no admin yet. Set ADMIN_USERNAME and ADMIN_PASSWORD in .env, "
            "then start the app again."
        )
    if not re.fullmatch(USERNAME_PATTERN, username):
        raise ConfigError(
            "ADMIN_USERNAME needs 3 to 50 letters, numbers, dots, dashes or underscores."
        )
    if not security.MIN_PASSWORD <= len(password) <= 200:
        raise ConfigError(
            f"ADMIN_PASSWORD needs {security.MIN_PASSWORD} to 200 characters."
        )
    db.execute(
        """INSERT INTO users
           (id, username, first_name, last_name, role_id, password_hash, must_change_password)
           VALUES (?, ?, 'First', 'Admin', ?, ?, 0)""",
        (str(uuid.uuid4()), username, role["id"], security.hash_password(password)),
    )
