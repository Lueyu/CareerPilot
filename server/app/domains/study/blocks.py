"""Bounded, declarative teaching artifacts. Source indexes refer to this message only."""
import json
import math
import re

from app.platform.i18n.core import Locale, message
from app.domains.study.teaching_tools import MAX_VISUAL_BLOCKS, V4_BLOCK_TYPES, normalize_v4_block, visual_tools_prompt
from app.domains.study.teaching_tools.registry import BLOCK_TYPE_ALIASES

FENCE = re.compile(r"(?:^|\r?\n)[ \t]*```study-blocks[ \t]*\r?\n([\s\S]*?)\r?\n[ \t]*```[ \t]*")
KINDS = {'architecture', 'flow', 'sequence', 'state'}
PRESETS = {'chunk', 'retry', 'checkpoint', 'queue'}

QUEUE = re.compile(r'队列|\bqueues?\b', re.I)
WORKER = re.compile(r'消费者|工作进程|\bworkers?\b', re.I)
RELATION = re.compile(r'交互|调用链|调用顺序|数据流|流转|状态机|状态转换|流程图|时序图|架构图|怎么.*(?:配合|串|协作)|interact|sequence diagram|data flow|state transition|walkthrough', re.I)
ARCHITECTURE = re.compile(r'模块|组件|环节|服务|架构|modules?|components?|services?|architecture', re.I)
COOPERATION = re.compile(r'协作|配合|交互|串联|调用链|调用顺序|数据流|依赖关系|连接关系|work together|interact|call chain|data flow', re.I)
RECOVERY = re.compile(r'故障|失败|崩溃|宕机|重试|恢复|重复|重新投递|幂等|failure|crash|retry|recover|duplicate|redeliver|idempoten', re.I)
TEXT_ONLY = re.compile(r'(?:不要|不用|无需|别).{0,8}(?:图解|画图|图表|图示|配图)|(?:只要|只用|仅用|仅需|纯)\s*(?:文字|文本)|no diagrams?|text only|only (?:text|prose)', re.I)


def wants_teaching_diagram(action, question):
    return (action in ('explain', 'mechanism', 'why', 'project', 'improve')
            and not TEXT_ONLY.search(question)
            and (bool(ARCHITECTURE.search(question) and COOPERATION.search(question))
                 or bool(QUEUE.search(question) and WORKER.search(question) and RECOVERY.search(question))
                 or (len(question) >= 35 and bool(RELATION.search(question)))))


def teaching_diagram_fallback(question, language=None):
    if TEXT_ONLY.search(question) or not (QUEUE.search(question) and WORKER.search(question) and RECOVERY.search(question)):
        return None
    return normalize({
        'type': 'diagram', 'kind': 'sequence', 'basis': 'teaching',
        'title': message("diagram.title", language),
        'summary': message("diagram.summary", language),
        'nodes': [message("diagram.sender", language), message("diagram.queue", language), 'Worker', message("diagram.storage", language)],
        'edges': [[0, 1, message("diagram.submit", language)], [1, 2, message("diagram.deliver", language)], [2, 3, message("diagram.write", language)],
                  [2, 1, message("diagram.ack", language)], [1, 2, message("diagram.redeliver", language)]],
        'sources': [],
    }, [], 0)


def block_prompt(
    action,
    question,
    sources,
    *,
    language: Locale | None = None,
    include_visual_tools: bool = True,
    include_project_tools: bool = True,
    include_web_search_tools: bool = False,
    omit_fence_instructions: bool = False,
):
    if TEXT_ONLY.search(question):
        return message("blocks.text_only", language)
    base = message("blocks.instructions", language)
    if include_visual_tools and action not in ("interview", "interview_question", "notes"):
        from app.ai.harness.tools import agent_tools_prompt

        tools_tail = (
            visual_tools_prompt(language)
            + "\n"
            + agent_tools_prompt(
                language,
                include_project_tools=include_project_tools,
                include_web_search_tools=include_web_search_tools,
            )
        )
        return tools_tail if omit_fence_instructions else (base + "\n" + tools_tail)
    return base


def text(value, limit):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise ValueError('text')
    return value.strip()


def index(value, size):
    if type(value) is not int or not 0 <= value < size:
        raise ValueError('index')
    return value


def rows(value, low, high):
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise ValueError('list')
    return value


def normalize(raw, sources, position):
    if not isinstance(raw, dict):
        raise ValueError('object')
    kind = raw.get('type')
    # Legacy v3 exact paths preserved for backwards compatibility with existing clients & tests
    if kind == 'demo' and 'preset' in raw and 'controls' not in raw and raw.get('preset') in PRESETS:
        base = dict(id=f'b{position+1}', type=kind, title=text(raw['title'], 100), summary=text(raw['summary'], 1200))
        return dict(base, preset=raw['preset'])
    if kind == 'diagram' and raw.get('kind') in KINDS and 'layers' not in raw and 'node_details' not in raw and raw.get('basis') in ('teaching', 'project', 'proposal'):
        base = dict(id=f'b{position+1}', type=kind, title=text(raw['title'], 100), summary=text(raw['summary'], 1200))
        nodes = [text(n, 72) for n in rows(raw['nodes'], 2, 12)]
        edges = [[index(a, len(nodes)), index(b, len(nodes)), text(label, 100)] for a,b,label in rows(raw['edges'], 1, 20)]
        refs = [index(i, len(sources)) for i in rows(raw.get('sources', []),0,16)]
        if raw['basis'] == 'project' and not any(sources[i].get('kind') in ('project_code','project_test','project_caller','code') and not str(sources[i].get('path') or '').lower().endswith(('.md','.rst')) for i in refs):
            raise ValueError('missing code evidence')
        return dict(base, kind=raw['kind'], basis=raw['basis'], nodes=nodes, edges=edges, sources=refs)
    if kind == 'chart' and 'basis' in raw and 'data_origin' not in raw and raw.get('basis') in ('observed','teaching') and isinstance(raw.get('points'), list) and raw['points'] and isinstance(raw['points'][0], list):
        base = dict(id=f'b{position+1}', type=kind, title=text(raw['title'], 100), summary=text(raw['summary'], 1200))
        points = []
        for p in rows(raw['points'], 1, 12):
            observed = raw['basis'] == 'observed'
            rows(p, 4 if observed else 2, 4 if observed else 2)
            num = p[1]
            if type(num) not in (float, int) or not math.isfinite(num) or abs(num)>1e12:
                raise ValueError('number')
            point = [text(p[0], 70), num]
            if observed:
                ref = index(p[2], len(sources)); path = rows(p[3],1,6)
                data = json.loads(sources[ref]['text'])
                for key in path:
                    data = data[text(key,100)] if isinstance(data,dict) else data[index(key,len(data))]
                if type(data) not in (int,float) or data != num:
                    raise ValueError('unsupported metric')
                point.extend([ref,path])
            points.append(point)
        return dict(base, basis=raw['basis'], unit=text(raw['unit'],25), points=points)
    # W4 11-tool structured v4 blocks (including legacy aliases like "playbook")
    norm_kind = BLOCK_TYPE_ALIASES.get(kind.strip(), kind.strip()) if isinstance(kind, str) else kind
    if norm_kind in V4_BLOCK_TYPES or isinstance(raw.get('tool'), str):
        return normalize_v4_block(raw, sources, position)
    raise ValueError('unsupported block')


def _reject_json_const(val):
    raise ValueError(f"disallowed JSON constant: {val}")


def _strip_fence_match(text: str, match: re.Match[str]) -> str:
    before = text[: match.start()].rstrip()
    after = text[match.end() :].lstrip(" \t\r\n")
    if before and after:
        return f"{before}\n\n{after}".rstrip()
    return before or after.strip()


def extract_blocks(content, sources):
    if not isinstance(content, str) or not content:
        return content, []
    working = content
    blocks: list[dict] = []
    for _ in range(4):
        match = FENCE.search(working)
        if not match:
            break
        raw_payload = match[1]
        working = _strip_fence_match(working, match)
        if len(raw_payload) > 65536:
            continue
        try:
            parsed_rows = json.loads(raw_payload, parse_constant=_reject_json_const)
        except (ValueError, KeyError, TypeError, IndexError, OverflowError, RecursionError):
            continue
        if not isinstance(parsed_rows, list) or not parsed_rows:
            continue
        for raw in parsed_rows:
            if len(blocks) >= MAX_VISUAL_BLOCKS:
                break
            try:
                blocks.append(normalize(raw, sources or [], len(blocks)))
            except (ValueError, KeyError, TypeError, IndexError, OverflowError, RecursionError):
                continue
    return working, blocks
