"""Fail-closed filesystem loader and secret/schema validator for Tier-B Domain Packs."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.ai.harness.contracts.specs import SkillIndexEntry
from app.ai.packs.schema import (
    DeliveryHabitsFile,
    LoadedPack,
    PackCompetenciesFile,
    PackGrillTree,
    PackManifest,
    PackRubricFile,
    PackRubricSpec,
    PackStarterBankFile,
    PackValidationError,
)
from app.platform.security.chat_secret_guard import scrub_chat_secrets

_FORBIDDEN_PACK_EXTENSIONS = frozenset({
    ".py",
    ".pyc",
    ".sh",
    ".bash",
    ".zsh",
    ".ps1",
    ".bat",
    ".cmd",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
})


def resolve_packs_root() -> Path:
    """Resolve the Domain Packs directory from env, repo root, container root, or cwd."""
    env_dir = (os.environ.get("INTERVIEWBUDDY_PACKS_DIR") or "").strip()
    if env_dir:
        return Path(env_dir)

    repo_root = Path(__file__).resolve().parents[4]
    candidates = (
        repo_root / "packs",
        Path("/app/packs"),
        Path.cwd() / "packs",
    )
    for cand in candidates:
        if cand.exists() and cand.is_dir():
            return cand
    return repo_root / "packs"


def _read_clean_text(path: Path, *, pack_label: str) -> str:
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise PackValidationError(f"Pack {pack_label!r} failed reading {path.name}: {exc}") from exc
    scrubbed = scrub_chat_secrets(raw)
    if scrubbed.redacted:
        raise PackValidationError(
            f"Pack {pack_label!r} file {path.name!r} contains raw secret(s): {list(scrubbed.detected_kinds)}"
        )
    return raw


def _read_json_file(path: Path, *, pack_label: str) -> Any:
    raw = _read_clean_text(path, pack_label=pack_label)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PackValidationError(f"Pack {pack_label!r} has malformed JSON in {path.name}: {exc}") from exc


def _guard_pack_tree_safety(pack_dir: Path) -> None:
    root_resolved = pack_dir.resolve()
    for item in sorted(pack_dir.rglob("*")):
        if item.name.startswith(".") or "__pycache__" in item.parts:
            continue
        if item.is_symlink():
            raise PackValidationError(f"Pack {pack_dir.name!r} forbids symlinks: {item.name}")
        try:
            item.resolve().relative_to(root_resolved)
        except ValueError as exc:
            raise PackValidationError(f"Pack {pack_dir.name!r} path escapes bundle root: {item}") from exc
        if item.is_file() and item.suffix.lower() in _FORBIDDEN_PACK_EXTENSIONS:
            raise PackValidationError(
                f"Pack {pack_dir.name!r} must be declarative only; executable file rejected: {item.name}"
            )


def load_pack_dir(pack_dir: Path) -> LoadedPack:
    """Strictly load and fail-closed validate a single Domain Pack bundle directory."""
    if not pack_dir.exists() or not pack_dir.is_dir():
        raise PackValidationError(f"Pack directory does not exist: {pack_dir}")
    _guard_pack_tree_safety(pack_dir)

    pack_label = pack_dir.name
    manifest_path = pack_dir / "pack.json"
    if not manifest_path.is_file():
        raise PackValidationError(f"Pack {pack_label!r} missing required pack.json")
    manifest_raw = _read_json_file(manifest_path, pack_label=pack_label)
    try:
        manifest = PackManifest.model_validate(manifest_raw)
    except ValidationError as exc:
        raise PackValidationError(f"Pack {pack_label!r} invalid pack.json: {exc}") from exc

    comp_path = pack_dir / "competencies.json"
    if not comp_path.is_file():
        raise PackValidationError(f"Pack {manifest.id!r} missing required competencies.json")
    comp_raw = _read_json_file(comp_path, pack_label=manifest.id)
    try:
        competencies = PackCompetenciesFile.model_validate(comp_raw)
    except ValidationError as exc:
        raise PackValidationError(f"Pack {manifest.id!r} invalid competencies.json: {exc}") from exc

    rubrics_dir = pack_dir / "rubrics"
    if not rubrics_dir.is_dir():
        raise PackValidationError(f"Pack {manifest.id!r} missing required rubrics/ directory")
    rubric_files = sorted(rubrics_dir.glob("*.json"))
    if not rubric_files:
        raise PackValidationError(f"Pack {manifest.id!r} rubrics/ must contain at least one JSON file")
    rubrics_out: list[PackRubricSpec] = []
    seen_rubric_ids: set[str] = set()
    for rf in rubric_files:
        r_raw = _read_json_file(rf, pack_label=manifest.id)
        try:
            r_file = PackRubricFile.model_validate(r_raw)
        except ValidationError as exc:
            raise PackValidationError(f"Pack {manifest.id!r} invalid rubric file {rf.name}: {exc}") from exc
        for r in r_file.rubrics:
            if r.id in seen_rubric_ids:
                raise PackValidationError(f"Pack {manifest.id!r} duplicate rubric id: {r.id!r}")
            seen_rubric_ids.add(r.id)
            rubrics_out.append(r)

    trees_dir = pack_dir / "grill_trees"
    if not trees_dir.is_dir():
        raise PackValidationError(f"Pack {manifest.id!r} missing required grill_trees/ directory")
    tree_files = sorted(trees_dir.glob("*.json"))
    if not tree_files:
        raise PackValidationError(f"Pack {manifest.id!r} grill_trees/ must contain at least one JSON file")
    trees_out: list[PackGrillTree] = []
    seen_tree_ids: set[str] = set()
    for tf in tree_files:
        t_raw = _read_json_file(tf, pack_label=manifest.id)
        try:
            tree = PackGrillTree.model_validate(t_raw)
        except ValidationError as exc:
            raise PackValidationError(f"Pack {manifest.id!r} invalid grill tree {tf.name}: {exc}") from exc
        if tree.id in seen_tree_ids:
            raise PackValidationError(f"Pack {manifest.id!r} duplicate grill tree id: {tree.id!r}")
        seen_tree_ids.add(tree.id)
        trees_out.append(tree)

    starter_path = pack_dir / "starter_bank.json"
    if not starter_path.is_file():
        raise PackValidationError(f"Pack {manifest.id!r} missing required starter_bank.json")
    starter_raw = _read_json_file(starter_path, pack_label=manifest.id)
    try:
        starter_bank = PackStarterBankFile.model_validate(starter_raw)
    except ValidationError as exc:
        raise PackValidationError(f"Pack {manifest.id!r} invalid starter_bank.json: {exc}") from exc

    skills_dir = pack_dir / "skills"
    skill_entries: dict[str, SkillIndexEntry] = {}
    if manifest.pack_skills:
        if not skills_dir.is_dir():
            raise PackValidationError(f"Pack {manifest.id!r} declares pack_skills but missing skills/ directory")
        for skill_name in manifest.pack_skills:
            md_path = skills_dir / f"{skill_name}.md"
            if not md_path.is_file():
                raise PackValidationError(
                    f"Pack {manifest.id!r} references missing skill file skills/{skill_name}.md"
                )
            _read_clean_text(md_path, pack_label=manifest.id)
            from app.ai.harness.registry.skills import parse_skill_markdown
            try:
                entry = parse_skill_markdown(md_path, plugin_id=f"pack:{manifest.id}", pack_id=manifest.id)
            except Exception as exc:
                raise PackValidationError(
                    f"Pack {manifest.id!r} invalid skill markdown {md_path.name}: {exc}"
                ) from exc
            if entry.name != skill_name:
                raise PackValidationError(
                    f"Pack {manifest.id!r} skill {md_path.name} parsed name {entry.name!r} != {skill_name!r}"
                )
            skill_entries[skill_name] = entry

    delivery_habits: DeliveryHabitsFile | None = None
    asr_hotwords: tuple[str, ...] = ()
    if manifest.twin_coaching is not None:
        tc = manifest.twin_coaching
        root_resolved = pack_dir.resolve()

        def _resolve_coaching_file(rel: str) -> Path:
            cand = (root_resolved / rel).resolve()
            try:
                cand.relative_to(root_resolved)
            except ValueError as exc:
                raise PackValidationError(
                    f"Pack {manifest.id!r} twin_coaching path escapes bundle root: {rel!r}"
                ) from exc
            if not cand.is_file():
                raise PackValidationError(
                    f"Pack {manifest.id!r} twin_coaching missing file: {rel!r}"
                )
            return cand

        habits_path = _resolve_coaching_file(tc.delivery_habits_file)
        habits_raw = _read_json_file(habits_path, pack_label=manifest.id)
        try:
            delivery_habits = DeliveryHabitsFile.model_validate(habits_raw)
        except ValidationError as exc:
            raise PackValidationError(
                f"Pack {manifest.id!r} invalid {tc.delivery_habits_file}: {exc}"
            ) from exc

        hotwords_path = _resolve_coaching_file(tc.asr_hotwords_file)
        hotwords_raw = _read_clean_text(hotwords_path, pack_label=manifest.id)
        parsed_words: list[str] = []
        seen_words: set[str] = set()
        for raw_line in hotwords_raw.splitlines():
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped not in seen_words:
                seen_words.add(stripped)
                parsed_words.append(stripped)
        if not parsed_words:
            raise PackValidationError(
                f"Pack {manifest.id!r} {tc.asr_hotwords_file} must contain at least one hotword"
            )
        asr_hotwords = tuple(parsed_words)

        if tc.voice_mock_blueprint.supports_inline_exhibit:
            has_exhibit_case = any(
                q.exhibit is not None and q.answer_key is not None
                for q in starter_bank.questions
            )
            if not has_exhibit_case:
                raise PackValidationError(
                    f"Pack {manifest.id!r} sets supports_inline_exhibit=True but starter_bank.json lacks a scored Case question with exhibit and answer_key"
                )

    return LoadedPack(
        manifest=manifest,
        root_dir=pack_dir.resolve(),
        competencies=competencies,
        rubrics=tuple(rubrics_out),
        grill_trees=tuple(trees_out),
        starter_bank=starter_bank,
        skills=skill_entries,
        delivery_habits=delivery_habits,
        asr_hotwords=asr_hotwords,
    )


def load_packs_from_dir(packs_dir: Path) -> tuple[LoadedPack, ...]:
    """Load and validate all Domain Pack subdirectories inside `packs_dir` fail-closed."""
    if not packs_dir.exists() or not packs_dir.is_dir():
        raise PackValidationError(f"Packs root directory does not exist: {packs_dir}")

    subdirs = sorted(
        d for d in packs_dir.iterdir()
        if d.is_dir() and not d.name.startswith(".") and d.name != "__pycache__"
    )
    loaded: list[LoadedPack] = []
    seen_ids: set[str] = set()
    default_ids: list[str] = []
    for sub in subdirs:
        pack = load_pack_dir(sub)
        if pack.manifest.id in seen_ids:
            raise PackValidationError(f"Duplicate pack id {pack.manifest.id!r} in {packs_dir}")
        seen_ids.add(pack.manifest.id)
        if pack.manifest.is_default:
            default_ids.append(pack.manifest.id)
        loaded.append(pack)

    if len(default_ids) > 1:
        raise PackValidationError(f"Multiple packs marked is_default=True: {default_ids}")
    return tuple(loaded)


__all__ = [
    "load_pack_dir",
    "load_packs_from_dir",
    "resolve_packs_root",
]
