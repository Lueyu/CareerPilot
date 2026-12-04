"""Opt-in periodic alert loop. No OS scheduler is installed."""
import argparse
import asyncio
import json
import logging
import signal
from pathlib import Path

from app.entrypoints import personal_startup as _personal_startup  # noqa: F401
from app.db import SessionLocal, engine
from app.ai.telemetry.alerts.config import load_config
from app.ai.telemetry.alerts.incidents import tick


async def serve(cfg, factory=SessionLocal, *, ticks=None, stop=None):
    stop = stop or asyncio.Event()
    count, exit_code = 0, 0
    while not stop.is_set() and (ticks is None or count < ticks):
        result = await tick(factory, cfg, stop=stop)
        exit_code = max(exit_code, result['exit_code'])
        print(json.dumps({'tick': count + 1, **result}), flush=True)
        count += 1
        if ticks is not None and count >= ticks:
            break
        try:
            await asyncio.wait_for(stop.wait(), cfg.interval_seconds)
        except TimeoutError:
            pass
    return exit_code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--ticks', type=int, help='bounded actual periodic ticks, default runs until stopped')
    args = parser.parse_args()
    if args.ticks is not None and args.ticks < 1:
        parser.error('ticks must be positive')
    logging.basicConfig(level=logging.WARNING)
    try:
        cfg = load_config(args.config)
    except Exception:
        print(json.dumps({'health': 'UNKNOWN', 'exit_code': 2, 'reason': 'invalid_operator_configuration'}))
        return 2

    async def run():
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        previous = {}
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous[sig] = signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
        try:
            return await serve(cfg, stop=stop, ticks=args.ticks)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            await engine.dispose()
    return asyncio.run(run())


if __name__ == '__main__':
    raise SystemExit(main())
