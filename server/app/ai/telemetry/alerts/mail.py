"""Bounded child transport. Parent kills and reaps before releasing ownership."""
import json
import os
import sys
import threading

from app.platform.security.feedback_delivery import FeedbackUnavailable, _send, smtp_settings


def main():
    try:
        payload = json.loads(sys.stdin.buffer.read(65537))
        settings = smtp_settings(loopback_test=payload['loopback_test'])
    except Exception:
        return 10
    watchdog = threading.Timer(min(30, max(0.1, float(payload['deadline_seconds']))), lambda: os._exit(11))
    watchdog.daemon = True
    watchdog.start()
    try:
        _send(settings, payload['body'], subject=payload['subject'], message_id=payload['message_id'])
        return 0
    except FeedbackUnavailable:
        return 10
    except Exception:
        return 11
    finally:
        watchdog.cancel()


if __name__ == '__main__':
    raise SystemExit(main())
