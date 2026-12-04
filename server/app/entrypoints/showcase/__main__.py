"""CLI 入口：`python -m app.entrypoints.showcase`。"""
import asyncio

from app.entrypoints.showcase.runner import main

if __name__ == "__main__":
    asyncio.run(main())
