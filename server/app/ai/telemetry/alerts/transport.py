"""A total deadline also bounds stalled SMTP peers and shutdown."""
import asyncio
import json
import os
import sys
from pathlib import Path


async def send_mail(body, subject, delivery_id, cfg):
    env = {key: value for key, value in os.environ.items()
           if key.startswith('FEEDBACK_SMTP_') or key in ('FEEDBACK_TO', 'SYSTEMROOT', 'PATH', 'SSL_CERT_FILE')}
    root = Path(__file__).resolve().parents[4]
    env['PYTHONPATH'] = str(root)
    payload = json.dumps({'body': body, 'subject': subject, 'message_id': f'<{delivery_id}@interviewbuddy.invalid>',
                          'loopback_test': cfg.smtp_loopback_test, 'deadline_seconds': cfg.smtp_timeout_seconds}).encode()
    process = await asyncio.create_subprocess_exec(sys.executable, '-m', 'app.ai.telemetry.alerts.mail', cwd=root, env=env,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        async with asyncio.timeout(cfg.smtp_timeout_seconds):
            await process.communicate(payload)
    except (TimeoutError, asyncio.CancelledError) as exc:
        if process.returncode is None:
            process.kill()
        # Do not release the DB connection while any old SMTP sender is alive.
        await asyncio.shield(process.wait())
        if isinstance(exc, asyncio.CancelledError):
            raise
        return 'UNCERTAIN', 'smtp_total_timeout'
    return {0: ('DELIVERED', None), 10: ('FAILED', 'smtp_rejected_or_unavailable')}.get(
        process.returncode, ('UNCERTAIN', 'smtp_acceptance_unknown'))
