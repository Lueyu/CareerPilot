"""伴学只读项目源码证据检索子包（本地受限检出 + 历史分析快照）。"""
from app.domains.study.evidence_search import Search
from app.domains.study.project_evidence.checkout_reader import (
    MAX_CANDIDATE_FILES,
    MAX_ENTRIES,
    MAX_EXCERPTS,
    MAX_EXCERPT_BYTES,
    MAX_FILE_BYTES,
    MAX_SCAN_BYTES,
    MAX_SNAPSHOT_FILES,
    MAX_SNAPSHOT_RECORDS,
    MAX_TOTAL_BYTES,
    _allowed_path,
    _checkout,
    _linked,
    _open_directory,
    _read_checkout,
    _read_file,
    _source_lines,
)
from app.domains.study.evidence_search import term_hit
from app.domains.study.evidence_search import term_hit
from app.domains.study.evidence_search import term_hit
from app.domains.study.project_evidence.matcher import (
    Match,
    _snapshot_files,
    collect_project_evidence,
    snapshot_excerpts,
)

__all__ = [
    "MAX_CANDIDATE_FILES",
    "MAX_ENTRIES",
    "MAX_EXCERPTS",
    "MAX_EXCERPT_BYTES",
    "MAX_FILE_BYTES",
    "MAX_SCAN_BYTES",
    "MAX_SNAPSHOT_FILES",
    "MAX_SNAPSHOT_RECORDS",
    "MAX_TOTAL_BYTES",
    "Match",
    "Search",
    "_allowed_path",
    "_checkout",
    "_linked",
    "_open_directory",
    "_read_checkout",
    "_read_file",
    "_snapshot_files",
    "_source_lines",
    "collect_project_evidence",
    "snapshot_excerpts"
]
