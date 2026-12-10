"""Markdown skill index registry supporting YAML front-matter and heading extraction."""
from __future__ import annotations

from pathlib import Path
import re
from typing import Any

import yaml

from app.ai.harness.contracts.specs import SkillIndexEntry

_FRONT_MATTER_RE = re.compile(r"^---\r?\n([\s\S]*?)\r?\n---\r?\n?")


def parse_skill_markdown(
    md_path: Path,
    *,
    plugin_id: str,
    pack_id: str | None = None,
) -> SkillIndexEntry:
    raw = md_path.read_text(encoding="utf-8")
    meta: dict[str, Any] = {}
    body = raw
    fm_match = _FRONT_MATTER_RE.match(raw)
    if fm_match:
        loaded = yaml.safe_load(fm_match.group(1))
        if isinstance(loaded, dict):
            meta = loaded
        body = raw[fm_match.end() :]

    name = str(meta.get("name") or md_path.stem).strip()
    if not name:
        raise ValueError(f"Empty skill name in {md_path}")

    heading_title = ""
    first_prose = ""
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line or line == "---":
            continue
        if line.startswith("#"):
            if not heading_title and line.lstrip("#").strip():
                heading_title = line.lstrip("#").strip()
            continue
        if not first_prose:
            cleaned = re.sub(r"[*`]+", "", line).strip()
            if cleaned:
                first_prose = cleaned[:240]

    title = str(meta.get("title") or heading_title or name).strip()
    description = str(meta.get("description") or first_prose or title).strip()
    description_en = str(meta.get("description_en") or "").strip()
    raw_command = meta.get("command")
    if isinstance(raw_command, str) and raw_command.strip():
        command: str | None = raw_command.strip()
    elif re.search(rf"/{re.escape(name)}\b", title):
        command = f"/{name}"
    else:
        command = None

    raw_tags = meta.get("tags") or []
    tags = tuple(str(t).strip() for t in raw_tags if str(t).strip()) if isinstance(raw_tags, list) else ()
    return SkillIndexEntry(
        name=name,
        title=title,
        description=description,
        plugin_id=plugin_id,
        path=md_path,
        command=command,
        tags=tags,
        pack_id=pack_id,
        description_en=description_en,
    )


class SkillIndexRegistry:
    """In-memory catalog of skill index entries for progressive `load_skill` disclosure."""

    def __init__(self) -> None:
        self._items: dict[str, SkillIndexEntry] = {}

    def register_entry(self, entry: SkillIndexEntry) -> None:
        if not entry.name.strip():
            raise ValueError("Skill name must be non-empty")
        if entry.name in self._items:
            raise ValueError(f"Duplicate skill name: {entry.name!r}")
        self._items[entry.name] = entry

    def register_dir(
        self,
        skills_dir: Path,
        *,
        plugin_id: str,
        pack_id: str | None = None,
    ) -> list[SkillIndexEntry]:
        if not skills_dir.exists() or not skills_dir.is_dir():
            raise ValueError(f"Plugin {plugin_id!r} skills_dir does not exist: {skills_dir}")
        entries = [
            parse_skill_markdown(md_path, plugin_id=plugin_id, pack_id=pack_id)
            for md_path in sorted(skills_dir.glob("*.md"))
        ]
        for entry in entries:
            if entry.name in self._items:
                raise ValueError(f"Duplicate skill name: {entry.name!r}")
        for entry in entries:
            self._items[entry.name] = entry
        return entries

    def get(self, name: str) -> SkillIndexEntry | None:
        return self._items.get(name)

    def resolve_for_pack(
        self,
        name: str,
        *,
        pack_id: str | None = None,
        pack_registry: Any = None,
    ) -> SkillIndexEntry | None:
        clean = (name or "").strip().lstrip("/").lower()
        if not clean:
            return None
        if pack_id and pack_registry is not None:
            pack_entry = pack_registry.resolve_skill(clean, pack_id=pack_id)
            if pack_entry is not None:
                return pack_entry
        direct = self._items.get(clean)
        if direct is not None:
            return direct
        for candidate in self._items.values():
            if candidate.name.lower() == clean or (candidate.command or "").lstrip("/").lower() == clean:
                return candidate
        return None

    def merged_entries(
        self,
        *,
        pack_id: str | None = None,
        pack_registry: Any = None,
    ) -> tuple[SkillIndexEntry, ...]:
        merged: dict[str, SkillIndexEntry] = dict(self._items)
        if pack_id and pack_registry is not None:
            for entry in pack_registry.list_skills_for_pack(pack_id):
                merged[entry.name] = entry
        return tuple(merged.values())

    def read_content(self, name: str) -> str | None:
        entry = self._items.get(name)
        if entry is None or not entry.path.is_file():
            return None
        return entry.path.read_text(encoding="utf-8")

    def read_content_for_pack(
        self,
        name: str,
        *,
        pack_id: str | None = None,
        pack_registry: Any = None,
    ) -> tuple[SkillIndexEntry | None, str | None]:
        entry = self.resolve_for_pack(name, pack_id=pack_id, pack_registry=pack_registry)
        if entry is None or not entry.path.is_file():
            return entry, None
        return entry, entry.path.read_text(encoding="utf-8")

    def names(self) -> tuple[str, ...]:
        return tuple(self._items.keys())

    def all(self) -> tuple[SkillIndexEntry, ...]:
        return tuple(self._items.values())

    def clear(self) -> None:
        self._items.clear()

    def describe(
        self,
        query: str | None = None,
        *,
        pack_id: str | None = None,
        pack_registry: Any = None,
    ) -> list[dict[str, Any]]:
        q = (query or "").strip().lower()
        out: list[dict[str, Any]] = []
        source = (
            self.merged_entries(pack_id=pack_id, pack_registry=pack_registry)
            if (pack_id and pack_registry is not None)
            else self._items.values()
        )
        for entry in source:
            if q and not (
                q in entry.name.lower()
                or q in entry.title.lower()
                or q in entry.description.lower()
                or any(q in t.lower() for t in entry.tags)
            ):
                continue
            out.append(
                {
                    "name": entry.name,
                    "title": entry.title,
                    "description": entry.description,
                    "command": entry.command,
                    "tags": list(entry.tags),
                    "plugin_id": entry.plugin_id,
                    "pack_id": entry.pack_id,
                }
            )
        return out
