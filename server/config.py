"""Settings, read from environment variables and an optional .env file."""

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ConfigError(Exception):
    """A setting is missing or wrong. The message is safe to show."""


def load_env_file(path: Path) -> None:
    """Load KEY=VALUE lines. Variables that are already set win."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.removeprefix("export ").strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if value:
            os.environ.setdefault(key, value)


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    admin_username: str = ""
    admin_password: str = field(default="", repr=False)
    port: int = 8000
    enable_test_error: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        port = os.environ.get("PORT") or "8000"
        if not port.isdigit() or not 1 <= int(port) <= 65535:
            raise ConfigError("PORT must be a number from 1 to 65535.")
        return cls(
            data_dir=Path(os.environ.get("DATA_DIR") or ROOT / "data"),
            admin_username=os.environ.get("ADMIN_USERNAME", ""),
            admin_password=os.environ.get("ADMIN_PASSWORD", ""),
            port=int(port),
            enable_test_error=os.environ.get("ENABLE_TEST_ERROR", "").lower() == "true",
        )
