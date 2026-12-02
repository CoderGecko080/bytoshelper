"""Run the Bytos Helper service: ``python -m bytoshelper.backend``."""

from __future__ import annotations

import logging

import uvicorn

from bytoshelper.config import Settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings()
    uvicorn.run(
        "bytoshelper.backend.app:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
    )


if __name__ == "__main__":
    main()
