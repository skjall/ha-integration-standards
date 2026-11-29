"""Entry point: what the container runs."""

from __future__ import annotations

import logging

_LOGGER = logging.getLogger(__name__)


def main() -> int:
    """Start the add-on."""
    logging.basicConfig(level=logging.INFO)
    _LOGGER.info("{{name}} started")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
