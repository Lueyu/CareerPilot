"""In-memory fail-closed Domain Pack registry for Tier-B bundles (ai layer)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from app.ai.harness.contracts.specs import PackContract, SkillIndexEntry
from app.ai.packs.loader import load_packs_from_dir, resolve_packs_root
from app.ai.packs.schema import LoadedPack, PackGrillTree, PackValidationError


class PackRegistry:
    """Registry holding validated Tier-B Domain Packs, their contracts, skills, and grill trees."""

    def __init__(self) -> None:
        self._packs: dict[str, LoadedPack] = {}
        self._explicitly_cleared: bool = False

    def register(self, pack: LoadedPack, *, overwrite: bool = False) -> None:
        pid = pack.manifest.id
        if not overwrite and pid in self._packs:
            raise PackValidationError(f"Duplicate pack id: {pid!r}")
        if pack.manifest.is_default:
            for existing_id, existing in self._packs.items():
                if existing_id != pid and existing.manifest.is_default:
                    raise PackValidationError(
                        f"Cannot register default pack {pid!r}; {existing_id!r} is already default"
                    )
        self._packs[pid] = pack
        self._explicitly_cleared = False

    def load_from_dir(self, packs_dir: Path, *, clear: bool = True) -> list[LoadedPack]:
        loaded = load_packs_from_dir(packs_dir)
        staged: dict[str, LoadedPack] = {} if clear else dict(self._packs)
        for pack in loaded:
            if pack.manifest.id in staged:
                raise PackValidationError(f"Duplicate pack id: {pack.manifest.id!r}")
            if pack.manifest.is_default and any(
                existing.manifest.is_default for existing in staged.values()
            ):
                raise PackValidationError(f"Duplicate default pack: {pack.manifest.id!r}")
            staged[pack.manifest.id] = pack
        self._packs = staged
        self._explicitly_cleared = False
        return list(loaded)

    def load_default_packs(self, *, packs_dir: Path | None = None) -> list[LoadedPack]:
        """Load packs from default root; tolerates missing `packs/` unless env override was explicitly set."""
        self._explicitly_cleared = False
        explicit_env = bool((os.environ.get("INTERVIEWBUDDY_PACKS_DIR") or "").strip())
        root = packs_dir if packs_dir is not None else resolve_packs_root()
        if not root.exists():
            if explicit_env or packs_dir is not None:
                raise PackValidationError(f"Explicit packs directory does not exist: {root}")
            return []
        subdirs = [
            d for d in root.iterdir()
            if d.is_dir() and not d.name.startswith(".") and d.name != "__pycache__"
        ]
        if not subdirs:
            return []
        return self.load_from_dir(root, clear=True)

    def get(self, pack_id: str | None) -> PackContract | None:
        loaded = self.get_loaded(pack_id)
        return loaded.contract if loaded is not None else None

    def get_exact(self, pack_id: str | None) -> PackContract | None:
        """Return PackContract only on exact registered Pack ID match (no industry alias fallback)."""
        if not pack_id:
            return None
        loaded = self._packs.get(str(pack_id).strip())
        return loaded.contract if loaded is not None else None

    def get_loaded(self, pack_id: str | None) -> LoadedPack | None:
        if not pack_id:
            return None
        clean = str(pack_id).strip()
        if clean in self._packs:
            return self._packs[clean]
        return self.find_by_industry(clean)

    def get_default(self) -> LoadedPack | None:
        for pack in self._packs.values():
            if pack.manifest.is_default:
                return pack
        if "ai-engineering" in self._packs:
            return self._packs["ai-engineering"]
        return next(iter(self._packs.values()), None)

    def find_by_industry(self, industry_key: str | None) -> LoadedPack | None:
        clean = (industry_key or "").strip().lower()
        if not clean:
            return None
        for pack in self._packs.values():
            if pack.manifest.industry_key.lower() == clean:
                return pack
        for pack in self._packs.values():
            if any(alias.lower() == clean for alias in pack.manifest.legacy_industry_aliases):
                return pack
        return None

    def all(self) -> tuple[LoadedPack, ...]:
        ordered = sorted(
            self._packs.values(),
            key=lambda p: (0 if p.manifest.is_default else 1, p.manifest.id),
        )
        return tuple(ordered)

    def contracts(self) -> tuple[PackContract, ...]:
        return tuple(p.contract for p in self.all())

    def ids(self) -> tuple[str, ...]:
        return tuple(p.manifest.id for p in self.all())

    @property
    def explicitly_cleared(self) -> bool:
        return self._explicitly_cleared

    def clear(self) -> None:
        self._packs.clear()
        self._explicitly_cleared = True

    def resolve_skill(self, name: str, pack_id: str | None = None) -> SkillIndexEntry | None:
        clean = (name or "").strip().lstrip("/").lower()
        if not clean:
            return None
        loaded = self.get_loaded(pack_id) if pack_id else None
        if loaded is None:
            return None
        direct = loaded.skills.get(clean)
        if direct is not None:
            return direct
        for entry in loaded.skills.values():
            if entry.name.lower() == clean or (entry.command or "").lstrip("/").lower() == clean:
                return entry
        return None

    def list_skills_for_pack(self, pack_id: str | None) -> tuple[SkillIndexEntry, ...]:
        loaded = self.get_loaded(pack_id) if pack_id else None
        if loaded is None:
            return ()
        return tuple(loaded.skills.values())

    def get_grill_trees(self, pack_id: str | None = None) -> tuple[PackGrillTree, ...]:
        if pack_id:
            loaded = self.get_loaded(pack_id)
            return loaded.grill_trees if loaded is not None else ()
        out: list[PackGrillTree] = []
        for pack in self.all():
            out.extend(pack.grill_trees)
        return tuple(out)

    def describe(self, query: str | None = None) -> list[dict[str, Any]]:
        q = (query or "").strip().lower()
        out: list[dict[str, Any]] = []
        for pack in self.all():
            m = pack.manifest
            if q and not (
                q in m.id.lower()
                or q in m.name_zh.lower()
                or q in m.name_en.lower()
                or q in m.industry_key.lower()
                or any(q in t.name_zh.lower() or q in t.name_en.lower() for t in m.tracks)
            ):
                continue
            out.append(
                {
                    "id": m.id,
                    "version": m.version,
                    "name_zh": m.name_zh,
                    "name_en": m.name_en,
                    "industry_key": m.industry_key,
                    "default_practical_format": m.default_practical_format,
                    "is_default": m.is_default,
                    "tracks": [t.id for t in m.tracks],
                    "pack_skills": list(m.pack_skills),
                    "workflows": list(m.workflows),
                    "allowed_tools": list(m.allowed_tools),
                    "ui_capabilities": m.ui_capabilities.model_dump(),
                }
            )
        return out


__all__ = ["PackRegistry"]
