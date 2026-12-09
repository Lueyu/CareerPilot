from datetime import datetime, timezone
import re

from fastapi import HTTPException
from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import JSONB

from app.config import get_settings
from app.platform.i18n.core import request_language
from app.models.study_chat import StudyMessage, StudySession


async def admit_generation(session, workspace_id, *, is_eval: bool = False):
    """Caller holds the Workspace row lock until its turn is committed."""
    settings = get_settings()
    await session.execute(select(func.pg_advisory_xact_lock(20261128, 1101)))
    active = select(StudySession.workspace_id).join(
        StudyMessage, StudyMessage.session_id == StudySession.id,
    ).where(
        StudyMessage.role == "assistant", StudyMessage.status == "generating",
        StudyMessage.expires_at > func.clock_timestamp(),
    ).subquery()
    total, workspace = (await session.execute(select(
        func.count(), func.count().filter(active.c.workspace_id == workspace_id),
    ).select_from(active))).one()
    ws_limit = settings.study_generation_eval_workspace_limit if is_eval else settings.study_generation_workspace_limit
    global_limit = settings.study_generation_eval_global_limit if is_eval else settings.study_generation_global_limit
    if workspace >= ws_limit or total >= global_limit:
        detail = ("学习回复正在生成，请稍后重试。" if request_language() == "zh-CN"
                  else "Study generation capacity is full. Retry shortly.")
        raise HTTPException(429, detail, headers={"Retry-After": "2"})
    return {
        "workspace_id": workspace_id,
        "workspace_limit": ws_limit,
        "global_accepted_limit": global_limit,
    }


def generation_event(trace, event, attempt):
    trace["lifecycle"] = [*(trace.get("lifecycle") or [])[-31:], {
        "event": event, "attempt": attempt, "at": datetime.now(timezone.utc).isoformat(),
    }]


def interrupted_coach(event):
    trace = func.coalesce(StudyMessage.coach["trace"], literal({}, type_=JSONB))
    events = func.coalesce(StudyMessage.coach["trace"]["lifecycle"], literal([], type_=JSONB))
    terminal = func.jsonb_build_object(
        "stage", "interrupted", "error_kind", event, "lifecycle",
        events.op("||")(func.jsonb_build_array(func.jsonb_build_object(
            "event", event, "attempt", StudyMessage.attempt, "at", func.clock_timestamp(),
        ))),
    )
    return StudyMessage.coach.op("||")(func.jsonb_build_object("trace", trace.op("||")(terminal)))


_PROJECT_DISCOVERY_CUE_RE = re.compile(
    r"项目|经历|经验|简历|深挖|拷打|架构|系统设计|源码|仓库|模块|负责|主导|"
    r"\b(?:star|project|experience|resume|architecture|repo(?:sitory)?|dossier)\b",
    re.I,
)
_EXAM_CUE_RE = re.compile(
    r"复盘|考试|考卷|试卷|模考|测评|错题|成绩|得分|分数|\b(?:exam|quiz|score|assessment)\b",
    re.I,
)
_PLAN_CUE_RE = re.compile(
    r"学习计划|复习计划|每日任务|排程|打卡|进度|短板|能力差距|"
    r"\b(?:study\s*plan|schedule|deadline|daily_minutes|benchmark|competency\s*gaps?)\b",
    re.I,
)
_JD_CUE_RE = re.compile(
    r"岗位要求|职位描述|任职(?:资格|要求)|目标岗位|对标\s*jd|\b(?:target\s*jd|job\s*description|jd)\b",
    re.I,
)
_IMPORT_NOTES_CUE_RE = re.compile(
    r"导入.{0,8}面经|归档.{0,8}面经|整理.{0,8}面经|面经.{0,8}(?:导入|归档|录入)|"
    r"\bimport[_\s]+(?:interview|notes)\b|https?://",
    re.I,
)
_PROJECT_IMPORT_CUE_RE = re.compile(
    r"(?:导入|添加|录入|同步|绑定|扫描).{0,10}(?:项目|仓库|代码|简历|经历|档案|主页|作品集)|"
    r"(?:项目|仓库|简历).{0,8}(?:导入|扫描|录入|入库)|"
    r"https?://|github\.com|gitee\.com|gitlab\.com|gitcode\.com|bitbucket\.org|"
    r"linkedin\.com|zhipin\.com|liepin\.com|maimai\.cn|lagou\.com|zhaopin\.com|51job\.com|nowcoder\.com|"
    r"boss直聘|领英|猎聘|脉脉|拉勾|智联招聘|前程无忧|"
    r"\b(?:import[_\s]+project|scan[_\s]+repo|github|gitee|gitlab|linkedin)\b",
    re.I,
)
_WEB_SEARCH_CUE_RE = re.compile(
    r"联网(?:搜|查)|全网搜|搜索一下|查一下|找一下.{0,12}(?:开源|项目|资料|文档|论文|仓库)|"
    r"\b(?:web[_\s]?search|search\s+(?:the\s+)?web|google\s+it|find\s+repo)\b",
    re.I,
)
_CONFIG_CONTROL_CUE_RE = re.compile(
    r"配置|设置|切换.{0,8}(?:模型|主题|语言|工作区|深色|浅色|暗黑|英文|中文)|"
    r"(?:模型|api\s*key|token|密钥|预算|配额|额度|路由|思考模式|输出长度|max_tokens|asr|语音识别)|"
    r"(?:连接|授权|绑定|解绑|查看).{0,8}(?:github|gitcode|仓库)|(?:私有仓库|私人仓库)|"
    r"(?:反馈|提意见|提建议|报\s*bug|吐槽|点赞|点踩|不好用)|"
    r"(?:资料库|知识库|文档|题库|播客|笔记|收藏|标签|合并题目|上传.{0,6}(?:文档|资料|简历))|"
    r"(?:能力对标|能力维度|能力域|权重|目标职级|目标岗位|目标线|考察侧重点|评分标准|rubric|入门题包|学习任务)|"
    r"(?:工作区|昵称|邮箱|主题|暗色|亮色|音效|触感|撤销|审计|改密码|删除工作区|开发者令牌)|"
    r"\b(?:config(?:ure)?|settings?|model|token|api[_\s]?key|budget|routing|thinking|github|gitcode|"
    r"feedback|bug\s*report|knowledge\s*base|podcast|benchmark|competency|rubric|workspace|theme|locale|undo)\b",
    re.I,
)
_PROPOSAL_CUE_RE = re.compile(
    r"笔记|记下来|保存(?:到|进)?|存(?:到|进)?(?:笔记|题库|记忆)|"
    r"出.{0,6}题|练习题|刷题|测验|记忆提案|发起.{0,6}提案|待审批|审批卡片|"
    r"\b(?:study\s*note|save\s*note|practice\s*question|propose|proposal|quiz\s*me)\b",
    re.I,
)
_MEMORY_CUE_RE = re.compile(
    r"记住|记下|帮我记|存(?:入|进)记忆|写入记忆|更新记忆|修改记忆|忘掉|忘记|删除记忆|"
    r"(?:改|修改|更新|替换|覆盖|调整)(?:一下|掉)?(?:我的|这个|那套|之前(?:记的)?|旧)?(?:长期)?(?:目标|偏好|档案|设定)|"
    r"(?:长期目标|旧偏好|旧设定).{0,8}(?:改|更新|替换|覆盖)|(?:以后|后面)都按这个来|"
    r"以后(?:请|都|不要|别)|每次(?:都|请)|长期(?:偏好|规则)|我叫|叫我|称呼我|"
    r"\b(?:remember|forget|update\s+memory|save\s+(?:to\s+)?memory|from\s+now\s+on|my\s+name\s+is|call\s+me)\b",
    re.I,
)
_NO_WRITE_CUE_RE = re.compile(
    r"别写库|不要写库|不写库|别建任务|别保存|不要保存|先别存|不用存|别落库|不要落库|别存入|"
    r"\b(?:do\s+not\s+save|don['’]t\s+save|no\s+write)\b",
    re.I,
)
_FORGET_MEMORY_CUE_RE = re.compile(r"删除记忆|忘掉|忘记")
_NICHE_VISUAL_CUE_RE = re.compile(
    r"交互|演示|模拟|沙盒|调参|图表|柱状图|折线图|曲线|指标|对比数据|延迟分布|吞吐|评分|"
    r"公式|推导|数学|概率|损失函数|思维导图|脑图|知识图谱|知识体系|知识树|全景|"
    r"\b(?:demo|lab|sandbox|simulat(?:e|ion)|checkpoint|retry|chart|metric|p99|latency|"
    r"throughput|benchmark|formula|equation|math|softmax|attention|entropy|loss|mindmap|mind\s*map|overview)\b",
    re.I,
)


def select_turn_tool_flags(
    turn: dict,
    question: str | None = None,
    *,
    context: dict | None = None,
) -> dict[str, bool]:
    """Compute per-turn OpenAI tool-schema pruning flags from session state and turn intent."""
    row = turn.get("row")
    ctx = (
        context
        if isinstance(context, dict)
        else (getattr(row, "context", None) if row is not None else turn.get("context"))
    )
    ctx = ctx if isinstance(ctx, dict) else {}
    coach = turn.get("coach") if isinstance(turn.get("coach"), dict) else {}
    action = str(turn.get("action") or "").strip().lower()
    session_mode = str(getattr(row, "active_mode", None) or "").strip().lower() if row is not None else ""
    hd = turn.get("hybrid_decision")
    panel_intent = str(getattr(hd, "panel_intent", None) or "").strip().lower() if hd is not None else ""

    q = (question if question is not None else turn.get("question") or "")
    q_str = str(q or "")

    active_skills = [str(s).strip().lstrip("/").lower() for s in (coach.get("active_skills") or []) if str(s).strip()]
    single = str(coach.get("active_skill") or "").strip().lstrip("/").lower()
    if single and single not in active_skills:
        active_skills.append(single)
    for ts in (turn.get("active_skills") or ()):
        norm_ts = str(ts).strip().lstrip("/").lower()
        if norm_ts and norm_ts not in active_skills:
            active_skills.append(norm_ts)
    active_skill_set = set(active_skills)
    grill_active = bool((turn.get("grill_state") or {}).get("active")) or ("grill" in active_skill_set)

    import_staging = ctx.get("interview_import")
    staged_items = import_staging.get("items") if isinstance(import_staging, dict) else None
    has_uncommitted_import = bool(
        isinstance(import_staging, dict)
        and staged_items
        and not import_staging.get("committed_at")
    )
    include_import_tools = has_uncommitted_import

    active_import_title = ""
    if has_uncommitted_import and isinstance(staged_items, list) and staged_items:
        try:
            active_idx = max(0, min(len(staged_items) - 1, int(import_staging.get("active_index", 0))))
            active_import_title = str((staged_items[active_idx] or {}).get("title") or "")
        except Exception:
            active_import_title = ""

    has_folder = bool(isinstance(ctx.get("authorized_folder"), dict) and ctx["authorized_folder"].get("file_count"))
    if "project_id" in turn or "nl_bound_project_id" in turn:
        has_bound_project = (
            turn.get("project_id") is not None
            or turn.get("nl_bound_project_id") is not None
            or has_folder
        )
    else:
        has_bound_project = bool(turn.get("has_bound_project", False)) or has_folder

    has_unarchived_projects = bool(turn.get("has_unarchived_projects", has_bound_project))
    proj_probe = f"{q_str}\n{active_import_title}"
    has_project_cue = bool(
        turn.get("project_relevant")
        or action in ("project", "improve")
        or session_mode == "project"
        or bool(active_skill_set & {"grill", "project", "star", "sysdesign", "postmortem", "resume", "profile"})
        or _PROJECT_DISCOVERY_CUE_RE.search(proj_probe)
    )
    include_project_discovery = bool(has_unarchived_projects and (has_bound_project or has_project_cue))

    exam_review = turn.get("exam_review") if isinstance(turn.get("exam_review"), dict) else None
    has_exam_review = bool(exam_review and exam_review.get("exam_id")) or bool(ctx.get("active_exam_id"))
    include_exam_tools = bool(
        has_exam_review
        or "exam" in active_skill_set
        or panel_intent in ("exam", "history")
        or _EXAM_CUE_RE.search(q_str)
    )

    include_v5_action_tools = bool(
        grill_active
        or action in ("interview", "jd")
        or session_mode == "interview"
        or bool(active_skill_set & {"plan", "jd", "mock", "benchmark"})
        or panel_intent in ("plan", "jd", "import", "benchmark")
        or _PLAN_CUE_RE.search(q_str)
        or _JD_CUE_RE.search(q_str)
        or _IMPORT_NOTES_CUE_RE.search(q_str)
    )

    include_proposal_tools = bool(
        action in ("notes", "practice", "critique")
        or bool(active_skill_set & {"notes", "practice"})
        or _PROPOSAL_CUE_RE.search(q_str)
    )

    has_no_write_cue = bool(_NO_WRITE_CUE_RE.search(q_str))
    has_forget_cue = bool(_FORGET_MEMORY_CUE_RE.search(q_str))
    include_memory_tools = bool(
        (grill_active or "postmortem" in active_skill_set or _MEMORY_CUE_RE.search(q_str))
        and (not has_no_write_cue or has_forget_cue)
    )

    include_visual_tools = not bool(coach.get("workflow"))
    include_plan_gap_tools = bool(
        grill_active
        or action in ("jd",)
        or bool(active_skill_set & {"plan", "benchmark", "jd", "exam", "drill"})
        or panel_intent in ("plan", "benchmark", "jd", "exam", "history")
        or _PLAN_CUE_RE.search(q_str)
        or _EXAM_CUE_RE.search(q_str)
    )
    include_niche_visual_tools = bool(
        action == "demo"
        or bool(active_skill_set & {"demo", "benchmark"})
        or _NICHE_VISUAL_CUE_RE.search(q_str)
    )
    include_project_import_tools = bool(
        "profile" in active_skill_set
        or bool(_PROJECT_IMPORT_CUE_RE.search(q_str))
    )
    include_web_search_tools = bool(
        bool(_WEB_SEARCH_CUE_RE.search(q_str))
        or (include_project_import_tools and bool(re.search(r"搜|找|查|search|github|开源", q_str, re.I)))
    )
    include_config_tools = bool(
        coach.get("secret_redacted")
        or include_project_import_tools
        or panel_intent in ("benchmark", "jd", "plan", "import")
        or bool(_CONFIG_CONTROL_CUE_RE.search(q_str))
    )

    return {
        "include_proposal_tools": include_proposal_tools,
        "include_project_tools": has_bound_project,
        "include_project_discovery": include_project_discovery,
        "include_visual_tools": include_visual_tools,
        "include_import_tools": include_import_tools,
        "include_folder_tools": has_folder,
        "include_exam_tools": include_exam_tools,
        "include_v5_action_tools": include_v5_action_tools,
        "include_memory_tools": include_memory_tools,
        "include_plan_gap_tools": include_plan_gap_tools,
        "include_niche_visual_tools": include_niche_visual_tools,
        "include_project_import_tools": include_project_import_tools,
        "include_web_search_tools": include_web_search_tools,
        "include_config_tools": include_config_tools,
    }


_SENTENCE_BOUNDARIES = "。！？.!?\n"


def salvage_truncated_stream_result(
    result,
    fragments: list[str],
    *,
    artifact: str | None = None,
    language: str = "zh-CN",
):
    """Preserve substantial streamed prose at a complete sentence boundary when finish_reason=length."""
    from app.ai.llm.adapter import LLMCallResult

    if result is None or result.ok or artifact:
        return result
    meta = dict(result.meta or {})
    if str(meta.get("stream_error") or "").lower() != "output_truncated":
        return result
    streamed = "".join(fragments).strip()
    est_tokens = sum(1.0 if ord(ch) > 127 else 0.35 for ch in streamed)
    if len(streamed) < 200 or est_tokens < 60:
        return result
    if streamed[-1] not in _SENTENCE_BOUNDARIES:
        last_end = max(streamed.rfind(ch) for ch in _SENTENCE_BOUNDARIES)
        if last_end < 0:
            return result
        trimmed = streamed[: last_end + 1].rstrip()
        if len(trimmed) < 160:
            return result
        streamed = trimmed
    is_en = str(language or "zh-CN").lower().startswith("en")
    note = (
        '\n\n---\n> *This reply reached the model\'s single-turn output limit and wrapped up at a complete sentence. Reply "Continue" to expand further.*'
        if is_en
        else "\n\n---\n> *本轮回答已触达模型单次输出上限并自动收尾，直接回复「继续」即可接着展开。*"
    )
    meta["salvaged_truncation"] = True
    return LLMCallResult(
        ok=True,
        content=streamed + note,
        finish_reason="length",
        usage=result.usage,
        meta=meta,
    )
