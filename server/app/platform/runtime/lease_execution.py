"""Supervise one execution within a conservative, confirmed ownership window."""
import asyncio
import errno
import socket
import time
from dataclasses import dataclass

from sqlalchemy.exc import DBAPIError

from app.platform.runtime.failure_signals import FailureCode, record_failure


class LostLease(Exception):
    """The caller must not publish or automatically repeat unknown paid work."""


def transient_io(error: Exception) -> bool:
    if isinstance(error, (ConnectionError, TimeoutError)):
        return True
    # Only used after an established lease, never for initial configuration admission.
    if isinstance(error, socket.gaierror):
        return error.errno in {getattr(socket, name) for name in
                              ('EAI_AGAIN', 'EAI_NONAME', 'EAI_FAIL', 'EAI_NODATA') if hasattr(socket, name)}
    if isinstance(error, OSError):
        return error.errno in {errno.ECONNREFUSED, errno.ECONNRESET, errno.EHOSTUNREACH, errno.ENETUNREACH, errno.ETIMEDOUT}
    if isinstance(error, DBAPIError):
        state = getattr(error.orig, 'sqlstate', None) or getattr(error.orig, 'pgcode', '') or ''
        return error.connection_invalidated or state.startswith('08') or state in {'40001', '40P01', '57P01', '57P02', '57P03'}
    return False


@dataclass
class ConfirmedLease:
    seconds: float
    confirmed_until: float
    revoked: bool = False
    publishing: bool = False
    applied: bool = False

    @classmethod
    def before_rpc(cls, seconds: float):
        return cls(seconds, time.monotonic() + seconds)

    def remaining(self) -> float:
        return 0 if self.revoked else self.confirmed_until - time.monotonic()


async def run_with_lease(work, renew, lease: ConfirmedLease, heartbeat_seconds: float):
    """Only a successful renewal can advance the deadline, measured before RPC."""
    async def keep_alive():
        delay = heartbeat_seconds
        failures = 0
        while True:
            await asyncio.sleep(min(delay, max(0, lease.remaining())))
            if lease.remaining() <= 0:
                raise LostLease
            started = time.monotonic()
            try:
                async with asyncio.timeout(lease.remaining()):
                    valid = await renew()
            except Exception as error:
                if not transient_io(error):
                    record_failure(FailureCode.KEEPER_FAILED)
                    raise
                record_failure(FailureCode.LEASE_TRANSIENT)
                failures = min(6, failures + 1)
                delay = min(heartbeat_seconds * 2**failures, 2.0)
                continue
            if lease.remaining() <= 0:
                record_failure(FailureCode.LEASE_EXPIRED)
                raise LostLease
            if not valid:
                record_failure(FailureCode.LEASE_LOST)
                raise LostLease
            # A delayed/ambiguous commit cannot grant response-time + lease.
            lease.confirmed_until = started + lease.seconds
            failures, delay = 0, heartbeat_seconds

    task = asyncio.create_task(work)
    keeper = asyncio.create_task(keep_alive())
    try:
        while True:
            if task.done() and lease.applied:return task.result()
            remaining = lease.remaining()
            if remaining <= 0:
                record_failure(FailureCode.LEASE_EXPIRED)
                raise LostLease
            done, _ = await asyncio.wait({task, keeper}, timeout=remaining, return_when=asyncio.FIRST_COMPLETED)
            if keeper in done:
                try:
                    keeper.result()
                except LostLease:
                    # A terminal commit itself makes renewal return False. Resolve
                    # its ACK only within the existing window; SQL fences writes.
                    if lease.publishing:
                        try:
                            async with asyncio.timeout(max(0, lease.remaining())):
                                result = await asyncio.shield(task)
                            if lease.applied:return result
                        except TimeoutError:
                            pass
                    raise
                except asyncio.CancelledError:
                    record_failure(FailureCode.KEEPER_FAILED)
                    raise LostLease from None
                except Exception:
                    if task in done and lease.applied:return task.result()
                    raise
                record_failure(FailureCode.KEEPER_FAILED)
                raise LostLease
            if task in done:
                if lease.applied:return task.result()
                if lease.remaining() <= 0:
                    record_failure(FailureCode.LEASE_EXPIRED)
                    raise LostLease
                return task.result()
    finally:
        lease.revoked = True
        task.cancel()
        keeper.cancel()
        done, pending = await asyncio.wait({task, keeper}, timeout=2)
        for child in done:
            if not child.cancelled():child.exception()
        if pending:
            record_failure(FailureCode.CLEANUP_PENDING)
            for child in pending:
                child.cancel()
                child.add_done_callback(_observe_stopped)


def _observe_stopped(task):
    if not task.cancelled():task.exception()
