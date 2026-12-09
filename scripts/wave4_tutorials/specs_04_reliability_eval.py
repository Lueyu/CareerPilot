# -*- coding: utf-8 -*-
"""Wave 4 Track 4-D tutorials: F1 (PG Outbox), F4 (Graceful Drain), and D5 (Shadow Judge)."""
from __future__ import annotations

F1_SPEC = {
    "id": "F1",
    "chapter": "4-D · 跨机零重付费、优雅排水与影子复评（F1 + F4 + D5）",
    "priority": "P1",
    "tier": "deep",
    "meta_note": "PR #118 (903725e) · PostgreSQL Outbox 唯一键 + Fencing Token · kill -9 跨机 0 重付",
    "title": "跨节点 PostgreSQL Outbox 防双付架构：Worker 被 kill -9 后另一台机器直接领走结果零重复调用",
    "summary": (
        "抛弃仅存于单机磁盘的文件 Outbox，在共享 PostgreSQL 落地 `assessment_step_outbox` 表"
        "（绑定 `(step_id, input_hash)` 唯一键、`fencing_token`、`result_sha256` 篡改校验与 ACK 门控 TTL 清理）；"
        "跨进程 `kill -9` 故障注入实测：节点 A 写出 Outbox 后被立即强杀，节点 B `8397.02ms` 完成接管，"
        "全流程付费 LLM 调用严格等于 `1` 次（`zero_double_pay_verified=true`）。"
    ),
    "pain_scene": {
        "scenario": (
            "Worker 节点 A 刚花钱调用完大模型拿到 JSON 评分结果，正准备提交到任务步骤完成态时突然被 `kill -9` 拔网线或机器宕机。"
            "以前因为回执缓存在节点 A 的本地磁盘目录 `personal/assessment-outbox` 里，无共享存储的节点 B 或重启容器接管任务后压根看不到磁盘文件，"
            "如果强行自动重跑就会向大模型再付一遍钱！"
        ),
        "root_cause": (
            "① 本地文件系统只绑定单节点宿主机生命周期，多副本 Worker 或容器重建后磁盘状态不可见；"
            "② 仅存数据库如果不带 `fencing_token` + `result_sha256` + `acknowledged_at` 三重锁，就无法抵御僵尸进程回写、数据篡改与过早清表丢失。"
        ),
        "map_position": (
            "`server/migrations/20261203_f1_assessment_step_outbox.sql` (`assessment_step_outbox`) ↔ "
            "`server/app/domains/assessment/worker/executor.py`（`save_pg_outbox` / `recoverable_pg_outbox_in_session` / `sweep_pg_outbox`）→ "
            "`assessment_jobs.complete_step`（确认 ACK）。"
        ),
        "svg_diagram": """<svg viewBox="0 0 880 245" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="F1 跨节点 PostgreSQL Outbox 零重付恢复时序">
  <rect x="8" y="8" width="864" height="229" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="24" y="28" width="252" height="190" rx="12" fill="#fff1f2" stroke="#fda4af"/>
  <text x="150" y="54" text-anchor="middle" fill="#881337" font-size="13" font-weight="bold">节点 A（遇 kill -9 崩溃）</text>
  <text x="40" y="84" fill="#334155" font-size="11.8">1. claim_step 获租约 + token=1</text>
  <text x="40" y="108" fill="#334155" font-size="11.8">2. 调用收费 Judge API（calls=1）</text>
  <text x="40" y="132" fill="#065f46" font-size="11.8" font-weight="bold">3. 写入 PG assessment_step_outbox</text>
  <text x="40" y="154" fill="#334155" font-size="11.8">   + result_sha256（未 ACK）</text>
  <text x="40" y="182" fill="#be123c" font-size="12" font-weight="bold">4. 💀 complete_step 前遭 kill -9</text>

  <line x1="276" y1="122" x2="318" y2="122" stroke="#475569" stroke-width="2"/>
  <rect x="318" y="28" width="244" height="190" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="440" y="54" text-anchor="middle" fill="#1e3a8a" font-size="13" font-weight="bold">共享 PostgreSQL Outbox</text>
  <text x="334" y="86" fill="#1e3a8a" font-size="11.8">• UNIQUE (step_id, input_hash)</text>
  <text x="334" y="112" fill="#1e3a8a" font-size="11.8">• result_sha256 fail-closed</text>
  <text x="334" y="138" fill="#1e3a8a" font-size="11.8">• 未 ACK 永不进入 TTL 清理</text>
  <text x="334" y="168" fill="#0f6251" font-size="11.8" font-weight="bold">零本地文件依赖（无状态磁盘）</text>

  <line x1="562" y1="122" x2="604" y2="122" stroke="#475569" stroke-width="2"/>
  <rect x="604" y="28" width="252" height="190" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="730" y="54" text-anchor="middle" fill="#065f46" font-size="13" font-weight="bold">节点 B（零本地文件接管）</text>
  <text x="620" y="84" fill="#334155" font-size="11.8">1. 租约过期后拿 token=2 重领</text>
  <text x="620" y="108" fill="#065f46" font-size="11.8" font-weight="bold">2. 查 PG Outbox 验签命中</text>
  <text x="620" y="132" fill="#065f46" font-size="11.8" font-weight="bold">3. 0 次 LLM 调用直接复用结果</text>
  <text x="620" y="156" fill="#334155" font-size="11.8">4. 原子置 acknowledged_at +</text>
  <text x="620" y="176" fill="#334155" font-size="11.8">   complete_step → SUCCEEDED</text>
  <text x="620" y="200" fill="#0f6251" font-size="11.5" font-weight="bold">接管总耗时 8.40s · 总计费 1 次</text>
</svg>""",
        "diagram_caption": "图 F1-1：共享 PostgreSQL Transactional Outbox 实现多节点跨进程崩溃零重复付费恢复",
        "jargon": [
            ("Transactional Outbox（事务发件箱）", "先在持久化库单独发件箱表里按幂等键落地昂贵外部调用的产物，哪怕下游状态发布崩溃，新接管者拿同一个 `input_hash` 直接取件而不重调外部 API。"),
            ("Fail-Closed Tamper Guard（校验防篡改闭门保护）", "落盘同步算好结果体的 `result_sha256`；恢复读取时重算一遍哈希，如果不匹配立刻 fail-closed 拒用，绝不采信受损 JSON。"),
            ("ACK-Gated TTL Sweep", "后台定时 `sweep_pg_outbox` 只删除 `acknowledged_at IS NOT NULL` 且超出保鲜窗口的记录——未确认 ACK 的救援箱记录哪怕设 `ttl_seconds=0` 也绝不删除。"),
        ],
    },
    "design_tradeoffs": {
        "analogy": (
            "以前点完外卖（花钱调完大模型）把小票塞进 Node A 前台抽屉，结果 A 断电着火，新来的 B 前台打开空抽屉只好花钱再点一单；"
            "现在小票直接上传大楼云端总账房并盖防伪印章（`result_sha256`），B 接班先查账房就能直接端菜上桌。"
        ),
        "core_mechanism": [
            "`save_pg_outbox` 在拿到付费 Judge 返回并提交到步骤最终状态前，先把结果用 `(step_id, input_hash)` 写入 `assessment_step_outbox`（带代次与 `fencing_token` 约束防止僵尸节点乱盖）。",
            "`recoverable_pg_outbox_in_session` 在后续接管者 `execute_claim` 预查阶段取出同 `step_id + input_hash` 记录，严格校对 `result_sha256` 与 `generation` 一致后直接返回给发布分支，`request_started=False`、外部调用数为 0。",
            "最终状态机 `complete_step` 推进到 `SUCCEEDED` 时在同一原子提交中回填 `acknowledged_at = now()`，只有已 ACK 的老箱记录才会在超越 TTL 后被清理。",
            "原本的本地磁盘 Outbox 仅保留为测试注入显式覆盖文件夹的兼容镜像，生产默认关闭，实现彻底无状态多机横向扩缩。",
        ],
        "alternatives": [
            (
                "把大块模型返回结果和状态变更直接塞在同一条 SQL 语句，省掉独立 `assessment_step_outbox` 表",
                "一旦步骤本身在持租约后处于 `RUNNING` 且遇中断转 `OUTCOME_UNKNOWN`（此时可能模型响应已回来但业务校验或网络刚断），如果没有独立发件箱表存下原结果，后续显式恢复只能再花钱调一遍模型。",
                "独立发件箱表让昂贵结果可以先独立存证，显式重试或跨机接管优先查证复用，完全做到 Exactly-Once Billing 效果。",
            ),
            (
                "按步骤超时后无条件重调模型而不写 Outbox",
                "对长耗时深度评分每次拔电源重启就会重复扣一遍昂贵 API 费，违背 AI 系统底线预算纪律。",
                "坚持：能确认未发请求退回 `QUEUED`；可能已发请求进 `OUTCOME_UNKNOWN` 人工/显式接管，如有 Outbox 则 0 花费完成！",
            ),
        ],
    },
    "bug_diff": {
        "title": "本机文件孤岛 Outbox vs 共享 PostgreSQL 带验签防篡改与 ACK 门控 Outbox",
        "bad_code": (
            "# 旧机制：产物仅存在 Worker 宿主机本地磁盘目录，多节点部署/容器销毁即失联，被迫重付费\n"
            "record_path = outbox_path(db_url, claim)\n"
            "save_outbox(record_path, claim, result)"
        ),
        "good_code": (
            "# 现行机制：付费请求成功后第一时间落共享 PG assessment_step_outbox，无本地文件依赖\n"
            "identity = await save_pg_outbox(factory, claim, result)\n"
            "# 任意机器新领同一 step 后，recover阶段重算 SHA-256 验签通过即 0 调用完成\n"
            "pg_identity, pg_recovered = prefetched_pg"
        ),
        "why_it_matters": (
            "Node A 被真实系统 `kill -9` 强杀后，干净节点 B 以 `0` 额外大模型调用完成全卷批改（实测 `docs/benchmarks/f1-f4-outbox-drain-20261203.json`）。"
        ),
    },
    "code_walkthroughs": [
        {
            "step_title": "步 1：save_pg_outbox 幂等写入与 result_sha256 防篡改摘要",
            "file_path": "server/app/domains/assessment/worker/outbox.py",
            "line_range": "L60-L60",
            "context_note": "先序列化规范 JSON 并计算 SHA-256，使用 PostgreSQL 唯一冲突守卫同一 `(step_id, input_hash)` 在同一代次不被反复写乱。",
            "code": (
                "async def save_pg_outbox(factory, claim, result: dict) -> dict:\n"
                "    raw_hash = hashlib.sha256(_canonical_json(result).encode('utf-8')).hexdigest()\n"
                "    # ON CONFLICT (step_id, input_hash) upsert guarded by generation & unacknowledged check\n"
                "    ..."
            ),
            "annotations": [
                ("L60-L128", "用确定性规范化 JSON 算 64 位 SHA-256；仅当未 ACK 或升级 `generation` 时允许安全更新，保留首写身份。"),
                ("L131-L168", "`recoverable_pg_outbox_in_session` 查行后重新校验 `generation` 与 `result_sha256`，哪怕半 bit 不符直接 fail-closed 丢弃。"),
                ("L172-L202", "`sweep_pg_outbox` 条件严格带 `.where(AssessmentStepOutbox.acknowledged_at.is_not(None), ...)`，未确认接管记录绝不清理。"),
            ],
        },
        {
            "step_title": "步 2：execute_claim 接管优先级与零本地磁盘默认行为",
            "file_path": "server/app/domains/assessment/worker/executor.py",
            "line_range": "L107-L107",
            "context_note": "默认不触发磁盘 IO（除非测试显式重指向 `OUTBOX_ROOT`），完全靠 `prefetched_pg` 在事务内顺带带回。",
            "code": (
                "local_mirror = OUTBOX_ROOT != _DEFAULT_OUTBOX_ROOT\n"
                "prefetched_pg = await recoverable_pg_outbox_in_session(session, claim)\n"
                "if recovered is not None:\n"
                "    result = recovered  # 0 LLM calls!\n"
                "else:\n"
                "    if unknown:\n"
                "        raise AssessmentJudgeError('OUTCOME_UNKNOWN', ...)\n"
                "    result = await evaluate(claim, cfg, repair)\n"
                "    identity = await save_pg_outbox(factory, claim, result)"
            ),
            "annotations": [
                ("L107-L109", "仅单次会话查询阶段就把 PG Outbox 记录顺带预取出来，不增加额外轮询成本。"),
                ("L137-L142", "只有 PG 也没存着可靠回执、且之前记为 `OUTCOME_UNKNOWN` 时才拒绝对撞并提示人工显式确认恢复。"),
                ("L144", "付费调用刚拿到结果立刻先存 PG Outbox 再进入最终计分状态推进，堵死两步之间宕机丢包窗口。"),
            ],
        },
    ],
    "interview_combat": {
        "project_hook": (
            "针对长耗时大模型批改任务的多节点容灾，我把单机磁盘发件箱升级成了基于 PostgreSQL `assessment_step_outbox` 的共享事务 Outbox 架构。"
            "用 `(step_id, input_hash)` 做唯一键、叠加 `fencing_token` 防僵尸回写、SHA-256 验签和 ACK 门控 TTL，"
            "我们用真实多进程 `kill -9` 故障注入测过：节点 A 拿到评分后强杀，干净的节点 B 在 8.4 秒完成接管且付费 LLM 总调用严格为 1 次。"
        ),
        "chains": [
            {
                "topic": "为什么要 Outbox 与 Fencing Token 而不是直接靠分布式锁",
                "q1": "不是已经有租约（lease）和数据库行锁了吗？为什么还需要独立 Outbox 表再加一个 `fencing_token`？",
                "intent1": "考察 Distributed Systems 对锁/租约失效边界与外部系统幂等的深刻理解。",
                "a1": (
                    "锁和租约只能保护数据库自己，保护不了外部公网 HTTP 模型调用！如果 A 节点拿到锁后 GC STW 了 50 秒、租约到期被 B 接管，同时 A 苏醒前刚好调完收费 API，"
                    "如果没在持久化 Outbox 记录结果并加单调递增的 `fencing_token`，就会出现「A 的旧结果晚到盖掉 B」或者「A 在落库前挂了导致 B 不知情再付一遍钱」。"
                    "PG Outbox 解决「A 挂前拿到的收费结果给 B 用」，`fencing_token` 解决「过期老僵节点永不篡改新状态」。"
                ),
                "q2": "如果发件箱表一天天涨大，怎么清理才既节省空间又绝不会误删一个还没完成提交的救命结果？",
                "intent2": "考察数据生命周期清理与状态机安全边界。",
                "a2": (
                    "我们在 `assessment_step_outbox` 上设计了 `acknowledged_at` 字段：只有当 `assessment_jobs.complete_step` 在同一事务中确定把评分结果、证据和快照全部安全写入主表后，"
                    "才盖戳更新 `acknowledged_at`。后台的 `sweep_pg_outbox` 只清理 `acknowledged_at IS NOT NULL` 且过期超出 TTL 的历史记录；哪怕 `ttl_seconds=0`，未 ACK 的记录一行都不准删。"
                ),
            },
        ],
    },
    "honest_boundaries": [
        "若崩溃发生在外部 HTTP 请求正在飞往供应商、但**尚未收到响应**的窗口内，由于无结果可存 Outbox，系统诚实遵循安全原则停留在 `OUTCOME_UNKNOWN` 等待人工恢复而不擅自重试扣费。",
        "当前单机本地部署依然完全可用同一套 PostgreSQL Outbox，多副本 Worker 部署只需共用同一 PostgreSQL 实例即可天然跨机生效。",
    ],
}

F4_SPEC = {
    "id": "F4",
    "chapter": "4-D · 跨机零重付费、优雅排水与影子复评（F1 + F4 + D5）",
    "priority": "P1",
    "tier": "deep",
    "meta_note": "PR #124 (836a908) · SIGTERM/stop-file 优雅排水 492ms 释租（对比 45s/180s TTL 提速 91x-365x）",
    "title": "优雅关停与在途租约秒级释放：滚动发布不杀半截任务、超时即刻放租不干等 3 分钟",
    "summary": (
        "实现 Worker `SIGINT`/`SIGTERM` 双阶信号与 Windows 协同 `--stop-file` 优雅排水、API `lifespan` 四路后台任务并行收尾、"
        "预调用（Pre-RPC）无损回退 `QUEUED` 以及超排水窗口即时释放租约；"
        "基准实测：短任务收到关停信号后 `934.82ms` 零丢失完结（不再领新单），慢任务超 250ms 排水窗口后 `492.35ms` 立刻释租"
        "（对比原先 `45,000ms / 180,000ms` 被动租约过期快 **91x–365x**）。"
    ),
    "pain_scene": {
        "scenario": (
            "每次升级重启后端或后台 Worker：如果正在跑一个 0.5 秒就能算完的小评分，一刀切 `kill` 直接让它白算转成失败；"
            "如果正在跑一个要等 120 秒的项目全库分析，被强杀后由于没人主动清 DB 租约，接班新 Worker 被迫死等满 **180 秒**（3 分钟！）租约自然过期才敢处理该任务，"
            "而同时 API 里的后台对话/导入任务也随着容器停机无声失踪卡在 `RUNNING`/`PARSING`！"
        ),
        "root_cause": (
            "① Worker 进程之前完全没有安装 `SIGTERM`/`SIGINT` 信号槽与 Windows 协同停机标志轮询，循环无视停机请求；"
            "② 拿到租约之后、刚要发起外部 RPC 前的窗口期若遇关停，只会直接放任死跑或标坏，缺乏无损还回 `QUEUED` 的 `release_step`；"
            "③ `docker-compose` / `Dockerfile` 缺乏足够的 `stop_grace_period`（需大于 Uvicorn `--timeout-graceful-shutdown` + lifespan 并行排水预算）。"
        ),
        "map_position": (
            "`entrypoints/workers/project_worker/`（信号/`stop-file` + `_run_drainable` + `WorkerHeartbeat(step_id=None)`）↔ "
            "`assessment_jobs.release_step` & `project_jobs.release_step` ↔ "
            "`main.py` lifespan 并行关停（`study_chat`, `bank`, `question_generation`, `live_exam_tasks`）↔ "
            "`docker-compose.yml` / `Dockerfile` / `deploy/personal-processes.ps1`。"
        ),
        "svg_diagram": """<svg viewBox="0 0 880 250" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="F4 优雅排水三态决策树">
  <rect x="8" y="8" width="864" height="234" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="26" y="72" width="175" height="92" rx="12" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="113" y="102" text-anchor="middle" fill="#92400e" font-size="13" font-weight="bold">收到 SIGTERM</text>
  <text x="113" y="124" text-anchor="middle" fill="#78350f" font-size="11.5">或 Win stop-file</text>
  <text x="113" y="146" text-anchor="middle" fill="#be123c" font-size="11.5" font-weight="bold">立即停止领新单</text>

  <line x1="201" y1="90" x2="256" y2="54" stroke="#475569" stroke-width="2"/>
  <line x1="201" y1="118" x2="256" y2="122" stroke="#475569" stroke-width="2"/>
  <line x1="201" y1="146" x2="256" y2="192" stroke="#475569" stroke-width="2"/>

  <rect x="256" y="24" width="598" height="58" rx="10" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="274" y="48" fill="#1e3a8a" font-size="12.5" font-weight="bold">态 1 · 还在本地查配置（未发外部 RPC）：Pre-RPC ContextVar 检查触发 release_step()</text>
  <text x="274" y="68" fill="#475569" font-size="11.5">→ 租约清零、回滚 attempt_count 与 model_calls，步骤无损恢复 QUEUED，接班节点秒级重领</text>

  <rect x="256" y="92" width="598" height="58" rx="10" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="274" y="116" fill="#065f46" font-size="12.5" font-weight="bold">态 2 · 已发外部 RPC 且在排水窗口内完成：等待 _run_drainable 优雅收口</text>
  <text x="274" y="136" fill="#0f6251" font-size="11.5">→ 实测 934.82ms 落库 SUCCEEDED（零重做损失）+ 置空心跳 step_id=None 后 0 码退出</text>

  <rect x="256" y="160" width="598" height="62" rx="10" fill="#fff1f2" stroke="#fda4af"/>
  <text x="274" y="184" fill="#881337" font-size="12.5" font-weight="bold">态 3 · 慢任务超出 drain_timeout（或二次强停）：立刻取消并 2s 限时收口释租</text>
  <text x="274" y="206" fill="#be123c" font-size="11.5">→ 实测 492.35ms 清租标记 OUTCOME_UNKNOWN（对比 45s/180s 被动 TTL 快 91x–365x！）</text>
</svg>""",
        "diagram_caption": "图 F4-1：Worker 收到停机信号后的三段精确分支状态机与时间契约对齐",
        "jargon": [
            ("Graceful Drain Window（排水窗口 `--drain-timeout`）", "收到第一次 `SIGTERM` 后给当前在途步骤留出一段体面收尾的时间；窗口内完结则零损失，超时立刻取消释租让位，收到第二次信号则当场强取消。"),
            ("Pre-RPC Release（外呼前无损退单）", "从领租约到真正往公网发 HTTP 请求之间，先检查 `_CURRENT_STOP_EVENT`；若已触发停机则直接退回 `QUEUED` 并撤销计数扣减，免掉 1 次不必要停机报错。"),
            ("Grace-Period Hierarchy（超时层级不等式）", "外层容器宽限（Docker `35s` / Win `12s`）必须严格大于内层进程排水上限（Uvicorn `30s` + API 并行 lifespan `5s` / Win worker `--drain-timeout 8`），绝不允许外层先用 `kill` 截胡。"),
        ],
    },
    "design_tradeoffs": {
        "analogy": (
            "好比餐厅快打烊时拉上门口牌子（「停止接新客」）：还没点单刚入座的客人礼貌劝退排到明早第一桌（Pre-RPC 回 `QUEUED`），"
            "已经下锅 8 秒钟能端上的菜让厨师颠两勺出锅完结（排水成功），而一锅得炖三小时的老母鸡则立刻关火封存锅贴上标签让早班接手，绝不等熄灯强拔电闸！"
        ),
        "core_mechanism": [
            "`entrypoints/workers/project_worker/` 注册 `SIGINT`/`SIGTERM` 处理器（首次置 `stop_event`，加 `stop_triggered` 同步标志防高频连发误漏后二次置 `force_cancel`），并在 Windows 同步运行 `--stop-file` 文件哨兵轮询；通过 `_CURRENT_STOP_EVENT` `ContextVar` 无侵入透传进 `execute_claim`，完好兼容既有位置参数测试替身。",
            "`assessment_jobs.release_step` & `project_jobs.release_step` 使用 `fencing_token` 校验归属后把尚未外呼的步骤安全退回 `QUEUED` 并回滚 `attempt_count` / `model_calls`。",
            "API `main.py` 在 `lifespan` `finally:` 用 `asyncio.gather(..., return_exceptions=True)` 并发收拢 4 路后台任务池（最长 5s）并与 Docker `stop_grace_period: 35s` / `--timeout-graceful-shutdown 30` 对齐；`bank.py`、`question_generation.py` 与 `domains/study/chat/` 捕获 `CancelledError` 时先保存 ID 并在 `asyncio.timeout(2)` 内重建会话把任务与 `Trace` 清晰标为中断/失败后正确 `raise`。",
            "Windows 启动脚本遵循外长内短：`--drain-timeout 8` 配合 `[double]$GracefulSeconds = 12`（4s 安全余量），不让外层先强杀。",
        ],
        "alternatives": [
            (
                "把 Worker 所有 `drain_timeout` 拉长到 120 秒等任意长分析任务跑完",
                "滚动升级和容器编排通常只给 30–35s 停机配额，设 120s 依然会被 Docker/K8s 发 `SIGKILL` 一刀毙命且卡死每次发版 2 分钟。",
                "短窗口（默认 8s/15s）救回绝大多数常规步骤，长分析任务则在 0.5 秒内主动解租标记 `OUTCOME_UNKNOWN`，发版丝毫不堵车。",
            ),
            (
                "直接在 `execute_claim` 函数最前面强行加上必传位置参数 `stop_event`",
                "会直接破坏仓库里大量用旧位置参数签名 mock `execute_claim` 的回归测试（如 `test_worker_service_order.py` 与 `test_alerts.py`）。",
                "使用 `ContextVar` `_CURRENT_STOP_EVENT` + 仅限关键字参数 `*, stop_event=None`，做到既有调用方与 mock 测试零破坏。",
            ),
            (
                "在 `bank.py` `CancelledError` 里 `session.rollback()` 后复用原本 ORM `trace` 实例调用 `finish_trace`",
                "实审查验时当场暴露重大隐蔽 Bug：`trace` 在新 `cancel_session` 中处于 detached 状态，`flush()` 根本不会向 PG 发 SQL `UPDATE`！",
                "在 `rollback()` 前先留存 `trace_id`，到 `cancel_session` 里重新 `get(Trace, trace_id)` 附着后再调 `finish_trace`，确保中断 Trace 100% 落库。",
            ),
        ],
    },
    "bug_diff": {
        "title": "跨 Session 幽灵 Trace 更新 + Win 停机宽限倒挂双 Bug 修复",
        "bad_code": (
            "# Bug 1: bank.py 跨 session 传 detached trace，commit 后 SQL 静默零执行\n"
            "await session.rollback()\n"
            "async with SessionLocal() as cancel_session:\n"
            "    await finish_trace(cancel_session, trace, 'FAILED', ...)\n"
            "# Bug 2: personal-processes.ps1 --drain-timeout 15 但外层 $GracefulSeconds=10，慢任务必被强杀"
        ),
        "good_code": (
            "# Fix 1: rollback 前存 trace_id，cancel_session 内重新 get() 挂载后更新\n"
            "trace_id = trace.id if trace is not None else None\n"
            "with suppress(Exception):\n"
            "    async with asyncio.timeout(1): await session.rollback()\n"
            "reloaded = await cancel_session.get(Trace, trace_id)\n"
            "if reloaded is not None: await finish_trace(cancel_session, reloaded, 'FAILED', ...)\n"
            "# Fix 2: --drain-timeout 8 配 $GracefulSeconds = 12（12s > 8s）"
        ),
        "why_it_matters": (
            "这两个缺陷纯靠肉眼走读或单测只看 ImportSession 状态极易漏网，独立审查 + 断电/中断测试把它们一起堵死在合入前。"
        ),
    },
    "code_walkthroughs": [
        {
            "step_title": "步 1：_run_drainable 双阶段信号等待与 ContextVar 透传",
            "file_path": "server/app/entrypoints/workers/project_worker/lifecycle.py",
            "line_range": "L152-L195",
            "context_note": "收到停机事件时先按预算等在途协程结束；遇二次信号或超时立刻 cancel 并清理当前心跳行 `step_id=None`。",
            "code": (
                "proj_token = _CURRENT_STOP_EVENT.set(stop_event)\n"
                "assess_token = assessment_worker._CURRENT_STOP_EVENT.set(stop_event)\n"
                "done, _ = await asyncio.wait({task, stop_waiter}, return_when=asyncio.FIRST_COMPLETED)\n"
                "if task in done:\n"
                "    return await task\n"
                "if drain_timeout_seconds > 0:\n"
                "    await asyncio.wait(wait_targets, timeout=drain_timeout_seconds, return_when=asyncio.FIRST_COMPLETED)\n"
                "if task.done():\n"
                "    return await task\n"
                "task.cancel()\n"
                "await asyncio.gather(task, return_exceptions=True)"
            ),
            "annotations": [
                ("L246-L247", "同时设置项目与评测两份 `ContextVar`，无论正在跑批改还是项目分析都能感知 `stop_event`。"),
                ("L254-L259", "若在外层被提前取消也会同步 cancel 内部 `task`，不漏野任务。"),
                ("L275-L284", "`wait_targets` 同时监听完成与 `force_cancel_event`（二次信号即时取消）；超时即刻触发内层 `CancelledError` 2s 速释租约。"),
                ("L552-L555", "退出 `serve()` 前把 `WorkerHeartbeat.current_step_id` 设为 `None`，避免运维面板看到僵尸运行中指标。"),
            ],
        },
        {
            "step_title": "步 2：Pre-RPC 无损放单 release_step 与 API 并发寿命池关停",
            "file_path": "server/app/domains/assessment/jobs.py",
            "line_range": "L1-L30",
            "context_note": "外呼前退单严验租约锁权后退回 `QUEUED`；API lifespan 并行收敛全部 4 组后台协程任务。",
            "code": (
                "async def release_step(session, claim):\n"
                "    step, run = await owned(session, claim)\n"
                "    if not step: await session.commit(); return False\n"
                "    step.status = 'QUEUED'; step.lease_owner = None; step.lease_expires_at = None\n"
                "    step.next_retry_at = None; step.attempt_count = max(0, step.attempt_count - 1)\n"
                "    await session.commit(); return True"
            ),
            "annotations": [
                ("assessment_jobs:225", "靠 `owned(session, claim)` 校验 `fencing_token` 和 `lease_owner`，绝不误改已易主的步骤。"),
                ("project_jobs:273", "项目分析同步把 `run.usage['model_calls']` 减回去，不冤枉扣调一次调用预算额度。"),
                ("main.py:99-105", "`asyncio.gather` 并行排空 4 条池子，把 worst-case 收口压到 ≤5 秒以契合 Docker `35s` 优雅退场窗。"),
            ],
        },
    ],
    "interview_combat": {
        "project_hook": (
            "在滚动升级和日常重启后台 Worker 与 API 服务时，我补全了从容器编排到进程内协程的全链条优雅排水方案："
            "Worker 捕获 `SIGTERM` / Windows 协同 `stop-file` 后立刻拒领新任务；还未发起外部 RPC 的无损退回 `QUEUED`；已起飞短任务给排水窗口跑完零丢失；"
            "慢任务超出预算则在半秒内立即主动放租标 `OUTCOME_UNKNOWN`（对比原先被动等 45s/180s TTL 提速 91x–365x），同时保证 Docker 宽限永远大于进程内部超时。"
        ),
        "chains": [
            {
                "topic": "优雅排水时的状态机一致性与超时契约",
                "q1": "收到 `SIGTERM` 关停正在运行的大模型评分 Worker，如果不马上杀进程，等一会之后到底怎么决定该放过还是强制取消？",
                "intent1": "考察关停时各阶段精确分界点（Pre-RPC vs Mid-Flight Fast vs Slow Timeout）。",
                "a1": (
                    "分成三段严格分叉：① 先置全局 `stop_event`，主循环下一秒就不许再领任何新步骤；"
                    "② 如果当前步骤刚拿租约，还在本地读 DB/校验配置没真发出外部 HTTP 调用（Pre-RPC 检查点），通过 `release_step` 撤销 `attempt_count` 原样放回 `QUEUED`；"
                    "③ 如果请求已发出：进入固定 `--drain-timeout` 等待窗，实测 350ms 左右短请求直接在 `934.82ms` 顺利跑完落盘 `SUCCEEDED`；若超 250ms–8s 仍未结束，"
                    "立即 cancel 任务并在 2 秒内带超时将租约清零标记 `OUTCOME_UNKNOWN`，实测 492ms 就能释放锁给新节点接管，完全避免干等 180 秒 TTL。"
                ),
                "q2": "容器里配 `--timeout-graceful-shutdown 30`、Docker `stop_grace_period: 35s`，这几个超时数字之间的数学约束是什么？",
                "intent2": "考察生产发布配置耦合关系调优能力（而非背数字）。",
                "a2": (
                    "核心约束是「外层强杀时限 > 所有内层排水上限之和」：Uvicorn 用满 30 秒等存量 HTTP/SSE 请求退出后，才会进 FastAPI 的 `lifespan finally`；"
                    "以前 4 个后台池如果串行各等 5 秒就要 17 秒，30+17=47s 必然在 35s 被 Docker 发 `SIGKILL` 强杀导致连接未正常 close！"
                    "所以我既把 `lifespan` 里的 `live_exam`/`study_chat`/`import`/`generation` 改成 `asyncio.gather` 并发 5s 收口，确保 30+5 <= 35s，又把 Windows 脚本改成外 `12s >` 内 `8s`。"
                ),
            },
        ],
    },
    "honest_boundaries": [
        "若宿主机停机命令不经过协同信号直接拔电源或发 `SIGKILL`（`kill -9`），应用层信号句柄无法执行，此时依靠共享 PG Outbox 与租约 TTL 兜底。",
        "Windows 平台上子进程不完整支持 POSIX `SIGTERM` 语义，本地守护脚本采用独立 `--stop-file` 文件旗标配合进程启停锁（`Enter-InterviewBuddyWorkerLock`）协作通知。",
    ],
}

D5_SPEC = {
    "id": "D5",
    "chapter": "4-D · 跨机零重付费、优雅排水与影子复评（F1 + F4 + D5）",
    "priority": "P1",
    "tier": "fast",
    "meta_note": "PR #121 (e9c260a) · Read-Only Shadow Judge · 0 污染官方成绩 · UI 同页对照",
    "title": "只读影子复评系统（Shadow Judge）：改 Prompt/换模型先做增量对照组，一比特不碰正式分",
    "summary": (
        "产品化上线 `POST /exams/{id}/shadow-review`（受模型限流器护航）、只读服务 `domains/assessment/grading/shadow_service.py` 与诊断报告页 `ShadowJudgePanel.tsx`；"
        "即便遇到被 `CONFIG_CHANGED` 或 `NON_OFFICIAL_PUBLICATION` 锁死的历史试卷，也能用新配置只读重评对照逐题分差与 Verdict 一致率；"
        "36 题 Golden Set（SHA-256 `5bd59ac4...`）基线 MAE `0.0`/一致率 `100%` 对照 `+1` 偏移 MAE `21.84`/一致率 `55.56%`，正式数据库成绩/能力快照 100% 不可变。"
    ),
    "pain_scene": {
        "scenario": (
            "工程师想升级新版评卷 Prompt 或换个更强的 Judge 模型（比如对比 `default` 与 `study_strong` 路由），"
            "迫切想知道「针对之前那批真实考过的历史试卷，新裁判到底比老裁判松了多少、哪些题裁决翻转了」，"
            "但又怕一跑重评就顺手改掉了学生原本的正式总分、能力快照和错题证据，而且历史试卷还常常因为模型配置变化被正式评分机拒绝（`CONFIG_CHANGED`）！"
        ),
        "root_cause": (
            "正式评分管道（`assessment_worker` / `assessment_jobs`）职责是强一致写回 `Exam.score`、`ExamAnswer.points`、`Evidence` 与 `CompetencySnapshot`，且严格拦截模型版本变更；"
            "以前缺乏一套彻底旁路（Bypass Official Mutation）、仅将结构化对照指标写进审计元数据并带上不可变证明的 Shadow Review 通道。"
        ),
        "map_position": (
            "`web/src/components/ShadowJudgePanel.tsx`（诊断报告页挂载，支持选路由/跑复评/历史切换）→ "
            "`exams.py` (`POST /exams/{id}/shadow-review` 受限流保护 + `GET /shadow-reviews`) → "
            "`domains/assessment/grading/shadow_service.py`（`run_shadow_exam_review` + `summarize_shadow_deltas`）。"
        ),
        "svg_diagram": """<svg viewBox="0 0 880 230" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="D5 只读影子复评零污染架构">
  <rect x="8" y="8" width="864" height="214" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="24" y="28" width="248" height="174" rx="12" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="148" y="54" text-anchor="middle" fill="#1e3a8a" font-size="13" font-weight="bold">历史考卷（只读快照）</text>
  <text x="40" y="84" fill="#334155" font-size="11.8">• Exam.score / status 锁定只读</text>
  <text x="40" y="108" fill="#334155" font-size="11.8">• ExamAnswer.points 永不改写</text>
  <text x="40" y="132" fill="#334155" font-size="11.8">• 允许 CONFIG_CHANGED /</text>
  <text x="40" y="152" fill="#334155" font-size="11.8">  NON_OFFICIAL_PUBLICATION</text>
  <text x="40" y="180" fill="#1d4ed8" font-size="11.5" font-weight="bold">先 flush 释放读锁后再并发/调用</text>

  <line x1="272" y1="114" x2="312" y2="114" stroke="#475569" stroke-width="2"/>
  <rect x="312" y="28" width="276" height="174" rx="12" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="450" y="54" text-anchor="middle" fill="#92400e" font-size="13" font-weight="bold">Shadow Evaluate（shadow_run_id=0）</text>
  <text x="328" y="84" fill="#78350f" font-size="11.8">• 可切 default / study_strong 路由</text>
  <text x="328" y="108" fill="#78350f" font-size="11.8">• 默认 use_cache=False 防假重合</text>
  <text x="328" y="132" fill="#78350f" font-size="11.8">• 记审计 Trace(assessment_shadow_review)</text>
  <text x="328" y="158" fill="#92400e" font-size="11.8" font-weight="bold">• 算 MAE / Verdict 一致率 / ±1pt 率</text>

  <line x1="588" y1="114" x2="628" y2="114" stroke="#475569" stroke-width="2"/>
  <rect x="628" y="28" width="228" height="174" rx="12" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="742" y="54" text-anchor="middle" fill="#065f46" font-size="13" font-weight="bold">UI 对照面板 &amp; 审计</text>
  <text x="644" y="84" fill="#064e3b" font-size="11.8">• 仅追加 Exam.summary[</text>
  <text x="644" y="104" fill="#064e3b" font-size="11.8">  'shadow_reviews'][-N]</text>
  <text x="644" y="132" fill="#065f46" font-size="11.8" font-weight="bold">• 官方 Evidence/Snapshot=0写</text>
  <text x="644" y="160" fill="#0f6251" font-size="11.5">基准: 65.0→87.5 分差异精析</text>
</svg>""",
        "diagram_caption": "图 D5-1：与正式评分写路径物理隔离的 Shadow Judge A/B 对照架构",
        "jargon": [
            ("Read-Only Shadow Evaluation（只读影子复评）", "拿线上的真实考卷输入新模型或新 Prompt 重评算分，只输出对比差值报表，绝对禁止碰正式总分、能力画像与错题证据。"),
            ("Verdict Agreement & ±1pt Rate", "对照核心校准指标：除了看总分 MAE，还核对「PASS/FAIL/PARTIAL 裁决是否翻转」以及逐题打分差是否在 1 分允许容差内。"),
            ("use_cache=False（影子防缓存假象）", "跑 Shadow 校准时默认关闭评分缓存（C3），防止查出旧缓存导致两条对照线虚假地呈现出 100% 一致。"),
        ],
    },
    "design_tradeoffs": {
        "analogy": (
            "好比法官审新案试行一套新版量刑参考表（Shadow Judge）：先拿过去 36 份已经归档生效的卷宗私下对照重新算一遍量刑，看看哪件差了 2 年、哪件罪名定性变了；"
            "无论算出来差异多大，原判生效档案一页不改！"
        ),
        "core_mechanism": [
            "端点挂载模型限流器（`POST /exams/{id}/shadow-review`），先校验考卷状态合规（`COMPLETED`/`SCORING_FAILED`/`NEEDS_REVIEW`/`FROZEN` 等），允许携带明确标志的 `config_changed_detected` 与 `non_official_source`。",
            "收集只读题目快照并 `ensure_revision` 后**显式 `session.flush()` 释放读写阶段锁边界**再顺序调 `evaluate(..., use_cache=False)`，同时为每题记 Trace span。",
            "通过 `summarize_shadow_deltas` 计算 `official_score_100`、`shadow_score_100`、`mean_abs_error`、`max_abs_error`、`verdict_agreement_rate` 与 `within_1pt_rate`。",
            "死守核心不变量：仅写回审计 `Trace` 与 `Exam.summary['shadow_reviews']` 有界历史切片，绝不触碰 `Exam.score`/`status`/`gained_points`/`ExamAnswer`/`CompetencySnapshot`。",
        ],
        "alternatives": [
            (
                "升级 Judge 版本时直接原地刷新数据库历史考试分数",
                "不仅会瞬间颠覆用户历史成绩和做题掌握度成长曲线（无法对比旧版做了哪些变化），而且一旦新版本有回滚需求更是灾难。",
                "先在 Shadow 面板定量看清楚 MAE、一致率与题级解释变化后再发布上线新正式配置。",
            ),
            (
                "做完 Shadow 只写本地测试脚本而不做成产品 API 和页面组件",
                "工程师换模型调优只能线下查数据库表，产品内无法针对某套真题直观对照打分细节与理由差距。",
                "`ShadowJudgePanel.tsx`（含路由选择、KPI 四卡片、逐题 `Δ` 表与官方不可变说明）让日常复盘一步到位。",
            ),
        ],
    },
    "bug_diff": {
        "title": "CONFIG_CHANGED 阻断重评 vs 只读 Shadow 旁路精准揭露漂移与分数差",
        "bad_code": (
            "# 旧评分 worker：模型或 Judge 版本只要跟入队时不一致立刻报 CONFIG_CHANGED 停机拒绝评估\n"
            "if run.model_fingerprint != model_fingerprint(cfg):\n"
            "    await jobs.fail_step(..., 'CONFIG_CHANGED')\n"
            "    return"
        ),
        "good_code": (
            "# 现行 Shadow 复评：如实打标 config_changed_detected=True 但放行评估，同时死守官方零写入\n"
            "res = await evaluate(claim, cfg, repair=None, use_cache=use_cache)\n"
            "# CRITICAL INVARIANT: Only assign `exam.summary`; NEVER touch `exam.score`, `exam.status`, or `ExamAnswer`.\n"
            "exam.summary = existing_summary"
        ),
        "why_it_matters": (
            "既完整保留官方历史考卷 `official_score_100=65.0` 一纹不动，又能测出新版 Judge (`87.5`) 及 36 题 Golden Set `+1` 偏移造成 `21.84` MAE 与 `55.56%` 一致率下降的量化真相。"
        ),
    },
    "code_walkthroughs": [
        {
            "step_title": "步 1：只读影子复评核心管道与不变量护栏",
            "file_path": "server/app/domains/assessment/grading/shadow_service.py",
            "line_range": "L159-L167",
            "context_note": "收集题目 payload 后调用 `session.flush()` 解开锁边界面，全部评分聚合由纯函数 `summarize_shadow_deltas` 核算。",
            "code": (
                "config_changed = bool(\n"
                "    run is not None and ((run.model_fingerprint and run.model_fingerprint != current_fp)\n"
                "    or (run.judge_version and run.judge_version != JUDGE_VERSION))\n"
                ")\n"
                "await session.flush()  # release locks before slow LLM evaluation\n"
                "...\n"
                "existing_summary['shadow_reviews'] = history[-MAX_STORED_SHADOW_REVIEWS:]\n"
                "# CRITICAL INVARIANT: Only assign `exam.summary`; NEVER touch `exam.score` / `ExamAnswer`.\n"
                "exam.summary = existing_summary"
            ),
            "annotations": [
                ("L207-L213", "诚实探测并记录 `config_changed_detected`，给前端面板提示对照条件变化，但不像正式引擎那样直接报错拒算。"),
                ("L239", "发起外部网络评分前强制 `flush()` 提交/释放前期写入锁边界。"),
                ("L335-L336", "白纸黑字只修改 `exam.summary` 元数据切片，并在隔离 PG 回归中逐列校验官方分与快照 100% 不变。"),
            ],
        },
        {
            "step_title": "步 2：前端 ShadowJudgePanel 对照表与不可变证明徽章",
            "file_path": "web/src/components/ShadowJudgePanel.tsx",
            "line_range": "L1-L30",
            "context_note": "挂在 DiagnosisReport 与 ExamReport 底部，支持切换 `default` / `study_strong` 路由并回溯历史多次影子记录。",
            "code": (
                "<select value={route} onChange={(e) => setRoute(e.target.value === 'study_strong' ? 'study_strong' : 'default')}>\n"
                "  <option value='default'>{t('study.shadowJudgeRouteDefault')}</option>\n"
                "  <option value='study_strong'>{t('study.shadowJudgeRouteStrong')}</option>\n"
                "</select>\n"
                "<span className='shadow-judge-immutable'>{t('study.shadowJudgeImmutableProof')}</span>"
            ),
            "annotations": [
                ("L95-L106", "工程师可直接在页面选标准路由或强模型路由现场重跑对照，无需手工敲 CLI 脚本。"),
                ("L148-L156", "当考卷曾遇 `CONFIG_CHANGED` 或 `NON_OFFICIAL_PUBLICATION` 时自动弹出清晰横幅提示参考语境。"),
                ("L214-L249", "逐题列出原判分/裁决、影子分/裁决、`Δ` 增减高亮色以及影子推理理由。"),
            ],
        },
    ],
    "interview_combat": {
        "project_hook": (
            "每次做 LLM-as-a-Judge 的 Prompt 迭代或换强弱模型时，行业里常缺线上安全回归渠道。我基于已经冻结的 36 题黄金标定集加上了产品级只读 Shadow Judge 系统："
            "既能在页面上选更强路由对照查看 MAE、Verdict 一致率与逐题差值，又能如实放行被 `CONFIG_CHANGED` 挡住的历史试卷并死守官方成绩 0 写入。"
        ),
        "chains": [
            {
                "topic": "如何确保 Shadow Evaluation 绝不污染正式数据且不虚构假一致",
                "q1": "如果这套系统正跑着线上用户的正式评卷和 Shadow 复评，你怎么从代码和测验上百分百确认 Shadow 没悄悄改动用户的成绩或统计面板？",
                "intent1": "考察线上 A/B / Shadow 系统的隔离写护栏设计。",
                "a1": (
                    "有四层硬隔离：① API 和服务层走独立函数 `run_shadow_exam_review`，完全绕开官方 `assessment_jobs.complete_step`、`Evidence` 写库和 `CompetencySnapshot` 发布器；"
                    "② 函数内用独立只读 payload (`shadow_run_id=0`)，最后只赋值 `exam.summary['shadow_reviews']` 有界列表，严禁写入 `Exam.score`/`status`；"
                    "③ 评测时强制传 `use_cache=False` 避免复用既有评分结果缓存制造虚假一致；④ 我们的测试与基准里直接从隔离 PG 重新读取考前/考后总分与 `Evidence` 行数验证 0 变更。"
                ),
                "q2": "如果一次影子复评要跑十几道开放题，请求一直捏着数据库事务和行锁等待公网 LLM 返回，岂不是把整张考卷表锁死？",
                "intent2": "考察生产环境下长耗时外部 RPC 与数据库事务边界的拆分能力。",
                "a2": (
                    "我们在进并发/逐题调用外部 Judge 模型前先刻意完成了只读输入快照装配并调用 `await session.flush()` 解耦读写事务边界，"
                    "再顺序执行 `evaluate()` 与写 Trace；端点自身挂上 LLM 限流策略保护全局吞吐。此外把所有历史被 `CONFIG_CHANGED` 或非正式标签锁住的卷宗都放行进来做定量比对，"
                    "实测历史卷官方分 `65.0` 保持恒定同时能精准呈现影子新分 `87.5` 与逐题 `+Δ` 解释理由。"
                ),
            },
        ],
    },
    "honest_boundaries": [
        "基准脚本里比较基准与宽松 `+1` 偏移时（MAE `0.0 → 21.84`，裁决一致率 `100% → 55.56%`）使用确定性可控评审桩演示敏感度；连接真实外部公网模型后同样流程可直接对比新旧模型分差。",
        "`Exam.summary['shadow_reviews']` 按保留上限裁剪最新历史次（`MAX_STORED_SHADOW_REVIEWS`），防止高频重复点击无限制膨胀行内 JSONB 体积，同时全量 Trace 留在 `traces` 表可查。",
    ],
}

SPECS_TRACK_4D = [F1_SPEC, F4_SPEC, D5_SPEC]
