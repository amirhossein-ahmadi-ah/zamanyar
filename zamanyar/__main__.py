"""``python -m zamanyar`` / ``zamanyar`` / ``python main.py``."""

from __future__ import annotations

import asyncio
import logging
import signal
import sys

from zamanyar.app import App
from zamanyar.core.config import load_settings


async def _amain() -> None:
    settings = load_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level, logging.INFO),
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S")
    app = App(settings)
    task = asyncio.create_task(app.run())
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, task.cancel)
        except NotImplementedError:          # Windows
            pass
    try:
        await task
    except asyncio.CancelledError:
        pass


def main() -> None:
    try:
        asyncio.run(_amain())
    except KeyboardInterrupt:
        pass
    except ValueError as exc:                # a missing BOT_TOKEN etc.
        sys.exit(f"❌ {exc}")


if __name__ == "__main__":
    main()
