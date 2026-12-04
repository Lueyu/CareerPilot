"""Controlled clocks/events test ownership, never live providers."""
import asyncio
import socket
import time

import pytest
from sqlalchemy.exc import ProgrammingError

from app.platform.runtime.failure_signals import FailureCode, failure_snapshot
from app.platform.runtime.lease_execution import ConfirmedLease, LostLease, run_with_lease, transient_io


@pytest.mark.asyncio
@pytest.mark.parametrize('fault', ['false', 'outage', 'programming', 'keeper_cancel', 'hung_rpc'])
async def test_keeper_stops_and_awaits_unknown_work(fault):
    calls, stopped, renewals = [], asyncio.Event(), []

    async def work():
        calls.append(1)
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    async def renew():
        renewals.append(1)
        if fault == 'false': return False
        if fault == 'outage': raise ConnectionError('PRIVATE_SENTINEL')
        if fault == 'programming': raise ProgrammingError('PRIVATE_QUERY', {}, Exception('PRIVATE_SENTINEL'))
        if fault == 'keeper_cancel': raise asyncio.CancelledError
        await asyncio.Event().wait()

    expected = ProgrammingError if fault == 'programming' else LostLease
    with pytest.raises(expected):
        await asyncio.wait_for(run_with_lease(work(), renew, ConfirmedLease.before_rpc(.08), .01), .5)
    assert calls == [1] and stopped.is_set()
    if fault in {'programming', 'false', 'keeper_cancel', 'hung_rpc'}:
        assert len(renewals) == 1


@pytest.mark.asyncio
async def test_late_confirmation_uses_rpc_start_not_response():
    lease = ConfirmedLease.before_rpc(.3)
    observed = []

    async def renew():
        started = time.monotonic()
        await asyncio.sleep(.03)
        observed.append(started)
        return True

    async def work():
        while not observed:
            await asyncio.sleep(.005)
        assert lease.confirmed_until <= observed[-1] + .301
        return 'one result'

    assert await run_with_lease(work(), renew, lease, .01) == 'one result'


@pytest.mark.asyncio
async def test_ambiguous_commit_never_extends_window():
    lease = ConfirmedLease.before_rpc(.06)
    original = lease.confirmed_until

    async def renew():
        # Simulate DB commit followed by lost response. No local acknowledgement.
        await asyncio.sleep(.005)
        raise ConnectionError('PRIVATE_SENTINEL')

    with pytest.raises(LostLease):
        await run_with_lease(asyncio.Event().wait(), renew, lease, .01)
    assert lease.confirmed_until == original


@pytest.mark.asyncio
async def test_shutdown_cancels_both_tasks_and_retains_reason():
    work_stopped, keeper_stopped = asyncio.Event(), asyncio.Event()
    entered = asyncio.Event()

    async def work():
        try: await asyncio.Event().wait()
        finally: work_stopped.set()

    async def renew():
        entered.set()
        try: await asyncio.Event().wait()
        finally: keeper_stopped.set()

    parent = asyncio.create_task(run_with_lease(work(), renew, ConfirmedLease.before_rpc(2), .01))
    await entered.wait()
    parent.cancel('original shutdown')
    with pytest.raises(asyncio.CancelledError, match='original shutdown'):
        await parent
    assert work_stopped.is_set() and keeper_stopped.is_set()


@pytest.mark.asyncio
@pytest.mark.parametrize('resolver_code', [getattr(socket, name) for name in
                         ('EAI_AGAIN', 'EAI_NONAME', 'EAI_FAIL', 'EAI_NODATA') if hasattr(socket, name)])
async def test_established_dns_endpoint_recovers_without_restarting_work(caplog, resolver_code):
    beats, calls = [], []

    async def renew():
        beats.append(1)
        if len(beats) == 1: raise socket.gaierror(resolver_code, 'PRIVATE_DB_HOST_KEY')
        return True

    async def work():
        calls.append(1)
        await asyncio.sleep(.07)
        return 42

    assert await run_with_lease(work(), renew, ConfirmedLease.before_rpc(.5), .01) == 42
    assert calls == [1] and len(beats) > 1
    assert 'PRIVATE_DB_HOST_KEY' not in caplog.text
    assert failure_snapshot()['counts'][FailureCode.LEASE_TRANSIENT] > 0


def test_programming_and_unrelated_io_errors_are_not_retryable():
    assert not transient_io(ValueError('PRIVATE'))
    assert not transient_io(OSError(13, 'PRIVATE_PERMISSION'))
    assert not transient_io(ProgrammingError('PRIVATE', {}, Exception('PRIVATE')))


@pytest.mark.asyncio
async def test_postcommit_renewal_false_does_not_overwrite_durable_success():
    lease=ConfirmedLease.before_rpc(.5)
    committed=asyncio.Event()
    async def work():
        lease.publishing=True
        committed.set()
        await asyncio.sleep(.04)  # Commit is durable but its client ACK is delayed.
        lease.applied=True
        return 'durably applied'
    async def renew():
        await committed.wait()
        return False
    assert await run_with_lease(work(),renew,lease,.01)=='durably applied'


@pytest.mark.asyncio
async def test_same_tick_keeper_programming_failure_beats_unpublished_work():
    ready=asyncio.Event()
    async def work():
        await ready.wait()
        return 'unpublished'
    async def renew():
        ready.set()
        raise ValueError('PRIVATE_PROGRAMMING')
    with pytest.raises(ValueError):
        await run_with_lease(work(),renew,ConfirmedLease.before_rpc(.5),.01)


@pytest.mark.asyncio
async def test_delayed_event_loop_cannot_confirm_after_old_window_expired():
    async def renew():
        time.sleep(.025)  # Controlled event-loop stall while the timeout callback cannot run.
        return True
    async def work():
        await asyncio.sleep(.075)
        return 'late unpublished result'
    with pytest.raises(LostLease):
        await run_with_lease(work(),renew,ConfirmedLease.before_rpc(.05),.035)
