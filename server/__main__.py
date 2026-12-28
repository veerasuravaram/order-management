import logging
import sys

import uvicorn

from .app import create_app
from .config import ROOT, ConfigError, Settings, load_env_file
from .tracing import make_provider


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    load_env_file(ROOT / ".env")
    try:
        settings = Settings.from_env()
        app = create_app(settings, make_provider())
    except ConfigError as error:
        sys.exit(f"Can't start: {error}")
    print(f"Open http://localhost:{settings.port}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=settings.port, log_level="info")


main()
