"""评分引擎(规则引擎版, Rubric-based; LLM 评分通过 AgentAdapter 接入)。

支持 6 大题型:
- single_choice / mcq: 选项精确匹配 -> CORRECT / WRONG
- multi_choice: 全对满分 / 漏选无错选按比例 PARTIAL / 含错选 0 分 WRONG
- fill_blank: 行内槽位关键词归一化匹配 (并支持 LLM 语义等价双轨)
- spot_bug: 选项/缺陷定位 + 理由关键词双轨评分
- open / code: rubric 要点关键词覆盖度 (正式评分走 LLM Judge)
"""
from __future__ import annotations

import re

from app.models import Question


def score_mcq(question: Question, choice_index: int | None) -> dict:
    correct = (question.rubric or {}).get("answer_index")
    if choice_index is None:
        return {"verdict": "WRONG", "points": 0.0, "hits": [], "misses": (question.rubric or {}).get("points", [])}
    ok = choice_index == correct
    return {
        "verdict": "CORRECT" if ok else "WRONG",
        "points": float((question.rubric or {}).get("max_points", 5.0)) if ok else 0.0,
        "hits": (question.rubric or {}).get("points", []) if ok else [],
        "misses": [] if ok else (question.rubric or {}).get("points", []),
    }


def score_multi_choice(question: Question, choice_indices: list[int] | None) -> dict:
    rubric = question.rubric or {}
    expected = {i for i in (rubric.get("answer_indices") or []) if type(i) is int}
    max_points = float(rubric.get("max_points", 5.0))
    options = question.options or []
    chosen = {i for i in (choice_indices or []) if type(i) is int and 0 <= i < len(options)}

    def _opt_point(idx: int) -> dict:
        label = chr(65 + idx) if idx < 26 else str(idx + 1)
        text = str(options[idx]) if idx < len(options) else f"Option {label}"
        return {"title": f"{label}. {text[:100]}", "keywords": [label]}

    if not chosen or not expected:
        return {
            "verdict": "WRONG",
            "points": 0.0,
            "hits": [],
            "misses": [_opt_point(i) for i in sorted(expected)],
        }

    wrong_picks = chosen - expected
    if wrong_picks:
        return {
            "verdict": "WRONG",
            "points": 0.0,
            "hits": [_opt_point(i) for i in sorted(chosen & expected)],
            "misses": [
                *[_opt_point(i) for i in sorted(expected - chosen)],
                *[{"title": f"误选: {_opt_point(i)['title']}", "keywords": []} for i in sorted(wrong_picks)],
            ],
        }

    if chosen == expected:
        return {
            "verdict": "CORRECT",
            "points": max_points,
            "hits": [_opt_point(i) for i in sorted(expected)],
            "misses": [],
        }

    # Strict non-empty subset without any wrong pick -> proportional partial credit.
    ratio = len(chosen) / len(expected)
    pts = round(max_points * ratio, 1)
    return {
        "verdict": "PARTIAL",
        "points": pts,
        "hits": [_opt_point(i) for i in sorted(chosen)],
        "misses": [_opt_point(i) for i in sorted(expected - chosen)],
    }


def _normalize_blank_text(text: str) -> str:
    return re.sub(r"[\s`\"'.,;:()\[\]{}，。；：（）【】]+", "", text.strip().casefold())


def score_fill_blank(question: Question, blanks: list[str] | None, *, semantic_matches: set[int] | None = None) -> dict:
    rubric = question.rubric or {}
    spec_blanks: list[dict] = rubric.get("blanks") or []
    max_points = float(rubric.get("max_points", 5.0))
    provided = blanks or []
    semantic = semantic_matches or set()

    if not spec_blanks:
        return {"verdict": "WRONG", "points": 0.0, "hits": [], "misses": [], "unmatched_indices": []}

    hits: list[dict] = []
    misses: list[dict] = []
    unmatched_indices: list[int] = []

    for idx, spec in enumerate(spec_blanks):
        raw_ans = str(provided[idx]).strip() if idx < len(provided) and provided[idx] is not None else ""
        accepted = [str(k).strip() for k in (spec.get("accepted_keywords") or []) if str(k).strip()]
        label = str(spec.get("label") or f"空位 {idx + 1}")
        entry = {"title": f"{label} ({' / '.join(accepted[:2])})", "keywords": accepted}

        if not raw_ans:
            misses.append(entry)
            continue

        norm_ans = _normalize_blank_text(raw_ans)
        exact_hit = any(
            _normalize_blank_text(kw) == norm_ans
            or (len(_normalize_blank_text(kw)) >= 3 and _normalize_blank_text(kw) in norm_ans)
            for kw in accepted
            if _normalize_blank_text(kw)
        )
        if exact_hit or idx in semantic:
            hits.append(entry)
        else:
            misses.append(entry)
            unmatched_indices.append(idx)

    ratio = len(hits) / max(1, len(spec_blanks))
    if ratio >= 0.999:
        verdict = "CORRECT"
    elif ratio >= 0.4 or len(hits) > 0:
        verdict = "PARTIAL"
    else:
        verdict = "WRONG"
    pts = round(max_points * ratio, 1)
    return {
        "verdict": verdict,
        "points": pts,
        "hits": hits,
        "misses": misses,
        "unmatched_indices": unmatched_indices,
    }


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-zA-Z_]{2,}|\d+", text.lower()))


def score_spot_bug(question: Question, *, choice_index: int | None, text: str | None) -> dict:
    rubric = question.rubric or {}
    max_points = float(rubric.get("max_points", 5.0))
    options = question.options or []
    expected_idx = rubric.get("answer_index")
    points_spec: list[dict] = rubric.get("points") or []
    top_keywords: list[str] = [str(k).strip() for k in (rubric.get("keywords") or []) if isinstance(k, str) and str(k).strip()]
    reason = (text or "").strip()

    if options and type(expected_idx) is int and 0 <= expected_idx < len(options):
        if type(choice_index) is not int or not 0 <= choice_index < len(options):
            return {
                "verdict": "WRONG",
                "points": 0.0,
                "hits": [],
                "misses": points_spec or [{"title": f"正确缺陷定位: {options[expected_idx]}", "keywords": []}],
            }
        if choice_index != expected_idx:
            return {
                "verdict": "WRONG",
                "points": 0.0,
                "hits": [],
                "misses": points_spec or [{"title": f"正确缺陷定位: {options[expected_idx]}", "keywords": []}],
            }
        # Choice is right: evaluate reason against rubric points with non-empty keywords.
        keyword_points = [
            p for p in points_spec
            if isinstance(p, dict) and any(isinstance(k, str) and k.strip() for k in (p.get("keywords") or []))
        ]
        if not keyword_points and top_keywords:
            keyword_points = [{"title": "根因与修复要点", "keywords": top_keywords}]
        if not keyword_points:
            # No keyword criteria defined: award full credit if user gave a non-empty explanation, else 60% PARTIAL if points_spec exists.
            if not points_spec or reason:
                return {
                    "verdict": "CORRECT",
                    "points": max_points,
                    "hits": [{"title": f"准确识别缺陷: {options[expected_idx]}", "keywords": []}],
                    "misses": [],
                }
            return {
                "verdict": "PARTIAL",
                "points": round(max_points * 0.6, 1),
                "hits": [{"title": f"准确识别缺陷: {options[expected_idx]}", "keywords": []}],
                "misses": points_spec,
            }
        reason_hits: list[dict] = []
        reason_misses: list[dict] = []
        tokens = _tokenize(reason)
        for p in keyword_points:
            kws = [k.strip() for k in (p.get("keywords") or []) if isinstance(k, str) and k.strip()]
            if reason and any(k.lower() in reason.lower() or k.lower() in tokens for k in kws):
                reason_hits.append(p)
            else:
                reason_misses.append(p)
        if not reason_misses:
            return {
                "verdict": "CORRECT",
                "points": max_points,
                "hits": [{"title": f"准确识别缺陷: {options[expected_idx]}", "keywords": []}, *reason_hits],
                "misses": [],
            }
        reason_ratio = len(reason_hits) / max(1, len(keyword_points))
        total_ratio = 0.6 + 0.4 * reason_ratio
        return {
            "verdict": "CORRECT" if total_ratio >= 0.95 else "PARTIAL",
            "points": round(max_points * total_ratio, 1),
            "hits": [{"title": f"准确识别缺陷: {options[expected_idx]}", "keywords": []}, *reason_hits],
            "misses": reason_misses,
        }

    # Text-only spot_bug: honor point keywords or top-level keywords without auto-crediting keyword-less entries.
    effective_points = [
        p for p in points_spec
        if isinstance(p, dict) and any(isinstance(k, str) and k.strip() for k in (p.get("keywords") or []))
    ]
    if not effective_points and top_keywords:
        effective_points = [{"title": kw, "keywords": [kw]} for kw in top_keywords]
    if not reason or not effective_points:
        return {"verdict": "WRONG", "points": 0.0, "hits": [], "misses": effective_points or points_spec}
    tokens = _tokenize(reason)
    hits = [
        p for p in effective_points
        if any(k.lower() in reason.lower() or k.lower() in tokens for k in (p.get("keywords") or []) if isinstance(k, str) and k.strip())
    ]
    misses = [p for p in effective_points if p not in hits]
    ratio = len(hits) / len(effective_points)
    verdict = "CORRECT" if ratio >= 0.999 else ("PARTIAL" if ratio >= 0.4 else "WRONG")
    return {"verdict": verdict, "points": round(max_points * ratio, 1), "hits": hits, "misses": misses}


def score_open(question: Question, text: str | None) -> dict:
    rubric = question.rubric or {}
    points: list[dict] = rubric.get("points", [])
    max_points = float(rubric.get("max_points", 5.0))
    if not text or not text.strip():
        return {"verdict": "WRONG", "points": 0.0, "hits": [], "misses": points}

    answer_tokens = _tokenize(text)
    hits: list[dict] = []
    misses: list[dict] = []
    for p in points:
        keywords = p.get("keywords", [])
        if not keywords:
            hits.append(p)
            continue
        if any(k.lower() in text.lower() or k.lower() in answer_tokens for k in keywords):
            hits.append(p)
        else:
            misses.append(p)

    ratio = len(hits) / max(1, len(points))
    if ratio >= 0.999:
        verdict = "CORRECT"
    elif ratio >= 0.4:
        verdict = "PARTIAL"
    else:
        verdict = "WRONG"
    pts = round(max_points * ratio, 1)
    return {"verdict": verdict, "points": pts, "hits": hits, "misses": misses}


def score_question(
    question: Question,
    *,
    choice_index: int | None,
    text: str | None,
    structured_answer: dict | None = None,
) -> dict:
    """统一入口: 按 6 种题型评分, 返回 {verdict, points, hits, misses}。"""
    qtype = getattr(question, "qtype", "open")
    if qtype in ("mcq", "single_choice"):
        return score_mcq(question, choice_index)
    if qtype == "multi_choice":
        indices = (structured_answer or {}).get("choice_indices")
        return score_multi_choice(question, indices)
    if qtype == "fill_blank":
        blanks = (structured_answer or {}).get("blanks")
        if blanks is None and isinstance(text, str) and text.strip():
            blanks = [part.strip() for part in text.split("|")]
        return score_fill_blank(question, blanks)
    if qtype == "spot_bug":
        eff_choice = choice_index if choice_index is not None else (structured_answer or {}).get("choice_index")
        eff_reason = text if (text and text.strip()) else (structured_answer or {}).get("reason")
        return score_spot_bug(question, choice_index=eff_choice, text=eff_reason)
    return score_open(question, text)


def build_feedback(question: Question, result: dict) -> dict:
    """构造逐要点点评与建议(报告用)。

    hit_points / missed_points 返回结构化要点(含 title + keywords),
    便于报告页展示「答到/漏掉哪些要点, 每个要点对应哪些关键词」。
    """
    rubric = question.rubric or {}
    advice = rubric.get("advice", "")
    hit_points = [
        {"title": h.get("title", ""), "keywords": h.get("keywords", [])}
        for h in result["hits"]
    ]
    miss_points = [
        {"title": m.get("title", ""), "keywords": m.get("keywords", [])}
        for m in result["misses"]
    ]
    next_hint = miss_points[0]["title"] if miss_points else (hit_points[-1]["title"] if hit_points else "")
    return {
        "hit_points": hit_points,
        "missed_points": miss_points,
        "advice": advice,
        "next": next_hint,
    }
