"""Start the Bytos Helper window: ``python -m bytoshelper.client``."""

from __future__ import annotations


def main() -> None:
    try:
        from bytoshelper.client.window import run
    except ImportError as exc:
        raise SystemExit(
            "The desktop window needs PySide6. On Windows, install the desktop extras:\n"
            "    pip install -e \".[desktop]\""
        ) from exc
    run()


if __name__ == "__main__":
    main()
