"""统一证据与上下文摘录信封构造器。"""
from __future__ import annotations

import json


def excerpt(kind, identifier, label, value, provenance):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return {"kind": kind, "id": identifier, "label": label, "text": text[:4000], "provenance": provenance}
