#!/usr/bin/env python3
"""Asurada bridge entry point. Configuration is entirely via env vars."""
import asyncio
import logging

from asurada_bridge.config import Config
from asurada_bridge.server import BridgeServer


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    cfg = Config.from_env()
    server = BridgeServer(cfg)
    try:
        asyncio.run(server.serve_forever())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
