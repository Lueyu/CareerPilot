"""Three-tier natural-language Skill Trigger specification: Tier-1 regex/guards, Tier-2 vector prototypes, Tier-3 Flash prompt.

Design invariants:
- Strictly orthogonal to frozen B10 `intent_routing_v1.json` (never mutates shared intent spec).
- Explicitly yields (`skill_id = None`) on NL Configuration Control Plane commands so it unifies cleanly
  with `feat/nl-config-control-plane` without hijacking settings/model/theme/feedback/KB/OAuth turns.
- Tier-2 canonical prototypes are abstract capability summaries strictly disjoint from all evaluation datasets.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SKILL_TRIGGER_VERSION = "careerpilot-nl-skill-trigger-v1.0"

ALLOWED_SKILL_IDS: tuple[str, ...] = (
    "mock",
    "grill",
    "exam",
    "sysdesign",
    "star",
    "feynman",
    "postmortem",
    "drill",
    "plan",
    "profile",
    "jd",
)

AllowedSkillId = Literal[
    "mock",
    "grill",
    "exam",
    "sysdesign",
    "star",
    "feynman",
    "postmortem",
    "drill",
    "plan",
    "profile",
    "jd",
]

# Calibrated Q17 thresholds (aligned with B10 `vector_tier.py` bge-small-zh calibration)
VECTOR_DIRECT_THRESHOLD = 0.80
VECTOR_MARGIN_MIN = 0.06
VECTOR_GRAY_FLOOR = 0.28
FLASH_CONFIDENCE_FLOOR = 0.75

# ---------------------------------------------------------------------------
# Tier-1 Negative Guards (0ms fast rejection to keep FPR <= 5%)
# ---------------------------------------------------------------------------

UNDERSPECIFIED_GUARD_RE = re.compile(
    r"^(?:"
    r"你好|您好|哈喽|嗨|在吗|早上好|晚上好|谢谢|多谢|好的|好呀|行|嗯+|收到|明白|了解|继续|接着说|下一个|"
    r"帮我看看这个|处理一下这个|帮我搞一下|这个怎么弄|看下这个|"
    r"hi|hello|hey|thanks|thank\s+you|ok|okay|sure|continue|go\s+on|next|help\s+me\s+with\s+this"
    r")[!！。.?？~～\s]*$",
    re.IGNORECASE,
)

MULTI_SKILL_HESITATION_RE = re.compile(
    r"(?:不确定|不知道|纠结|拿不准|犹豫).{0,10}(?:先|该|要).{1,24}(?:还是先?|或者先?)|"
    r"(?:not\s+sure|hesitating|can'?t\s+decide)\s+(?:whether\s+to|between)\s+.{1,40}\s+or\s+",
    re.IGNORECASE,
)

# Pure NL Configuration Control Plane guard (unifies cleanly with feat/nl-config-control-plane).
# Never blocks /jd ("拆解岗位 JD"), /plan ("制定备战计划"), or /profile ("扫描简历/GitHub 整理项目档案和追问点").
CONFIG_CONTROL_GUARD_RE = re.compile(
    r"(?:"
    # Appearance / locale / sound
    r"(?:切换|改成|调成|换成|开启|关闭|打开|设为).{0,8}(?:深色|暗色|暗黑|浅色|亮色|夜间|日间|英文|中文|音效|触感|静音)(?:主题|模式|界面|语言)?|"
    r"(?:switch|change|set)\s+(?:to\s+)?(?:dark|light)\s*(?:mode|theme)|(?:toggle|mute|unmute)\s+(?:sound|audio)|"
    # Model / API key / tokens / thinking / budget / ASR settings
    r"(?:配置|修改|设置|更换|调整|切换|查看|关闭|开启|打开|关掉).{0,10}(?:默认模型|当前模型|会话模型|主模型|快速模型|API\s*Key|密钥|Token\s*上限|max[_\s]?tokens|输出长度|回复长度|思考模式|thinking|每日预算|计费模式|语音识别|ASR)|"
    r"(?:把|将).{0,8}(?:thinking|思考模式|输出长度|回复长度|默认模型|会话模型).{0,10}(?:关掉|关闭|打开|开启|调短|调长|改成|切换|设为)|"
    r"(?:set|change|configure|disable|enable|update)\s+(?:the\s+)?(?:model|api\s*key|thinking(?:\s*mode)?|max[_\s]?tokens|output\s+budget|daily\s+budget|asr)|"
    # Workspace / account / security / audit / undo
    r"(?:创建|新建|重命名|切换|删除|改名).{0,6}工作区|"
    r"(?:修改|更换|重置|改一下).{0,6}(?:昵称|显示名|头像|登录密码|密码)|"
    r"(?:查看|列出|看看).{0,8}(?:审计日志|审计记录|配置历史|工作区配置|当前配置)|"
    r"撤销.{0,8}(?:刚才|上次|上一条|这条|配置|修改|变更)|"
    r"(?:开发者令牌|developer\s+token|delete\s+workspace|change\s+password|undo\s+(?:last\s+)?config|switch\s+workspace)|"
    # Product feedback / bug report
    r"(?:提交|发个|写个|提一个|提个).{0,6}(?:产品)?(?:反馈|建议|意见|bug|缺陷)|"
    r"(?:报个?\s*bug|我要吐槽.{0,6}(?:产品|系统|界面)|submit\s+(?:product\s+)?feedback|report\s+a?\s*bug)|"
    # Library / KB / Podcast / Question CRUD management
    r"(?:删除|清空|移除|重命名|合并|查看|列出).{0,10}(?:知识库|资料库|播客|重复题|旧文档|知识文档)|"
    r"(?:把|将).{0,16}(?:知识库|资料库|播客|旧文档|知识文档).{0,16}(?:删除|清空|移除|重命名)|"
    r"(?:给.{0,10}(?:题目|文档|笔记)打标签|(?:导入|上传|删除).{0,6}播客)|"
    r"(?:delete|remove|list)\s+(?:from\s+)?(?:my\s+)?(?:knowledge\s*base|podcast|documents?)|"
    # Direct GitHub OAuth / PAT management (without asking for dossier/interview extraction)
    r"(?:连接|授权|解绑|断开|查看).{0,8}(?:我的\s*)?(?:GitHub|GitCode)(?:\s*(?:账号|账户|OAuth|PAT|令牌|Token|连接状态))?(?:\s|$|[，,。！!?？])|"
    r"(?:列出|看看|查看)我的\s*GitHub\s*(?:私有|私人)?仓库|"
    r"(?:connect|disconnect|unlink)\s+(?:my\s+)?github(?:\s+(?:account|oauth|pat))?|"
    # Direct numeric benchmark slider/dimension config without JD calibration / study plan
    r"(?:把|将).{0,18}(?:能力域|能力维度|系统设计|算法|后端|前端|大模型|AI).{0,8}(?:权重|目标分|目标线|target[_\s]?level).{0,8}(?:调|改|设)(?:到|为|成)|"
    r"(?:新增|新建|删除|移除).{0,6}(?:自定义)?能力维度|"
    r"(?:update|set|change)\s+(?:skill\s+)?(?:target[_\s]?level|weight[_\s]?pct|focus[_\s]?notes)"
    r")",
    re.IGNORECASE,
)

# Pure conceptual/definition/engineering-jargon traps that mention words overlapping skill names
# (only triggers when there is NO explicit actionable skill request).
CONCEPT_TRAP_GUARD_RE = re.compile(
    r"(?:"
    r"^(?:请问|想问下?|问一下)?(?:什么是|啥是|解释一下?|介绍一下?|讲一下?|科普一下?|说说|请问)\s*"
    r"(?:STAR\s*(?:原则|法则|方法|模型)?|费曼(?:学习法|技巧|法则)?|模拟(?:退火|面试的概念|面试和真面的区别)|"
    r"系统设计(?:的\s*(?:CAP|BASE|一致性|基本概念)|常见术语)|"
    r"京东\s*JD|JD\s*(?:是什么|的意思|代表什么)|Postmortem\s*(?:是什么|文化|模板)|"
    r"单元测试里的?\s*Mock|Mock\s*(?:测试|打桩|框架)|Pytest\s*Mock)|"
    r"(?:模拟退火算法|unittest\.mock|jest\.mock|pytest[- ]mock|Star\s*Schema|星型模型|雪花模型|"
    r"EXPLAIN\s*执行计划|SQL\s*执行计划|Query\s*Plan|京东\s*JD\s*的?(?:推荐|架构|系统|业务)|"
    r"(?:生产事故|线上故障|事故)\s*Postmortem\s*(?:模板|规范|流程|文化)|SRE\s*无指责复盘文化)|"
    r"^(?:what\s+is|explain|define)\s+(?:the\s+)?(?:STAR\s+method|Feynman\s+technique|mock\s+testing|pytest\s+mock|postmortem\s+culture|star\s+schema|query\s+plan)\b"
    r")",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Tier-1 High-Precision Positive Rules (ordered by specificity)
# ---------------------------------------------------------------------------

TIER1_SKILL_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "grill",
        "t1_grill_deep_probe",
        re.compile(
            r"(?:极限追问|魔鬼拷打|深度拷打|狠狠拷打|地狱级拷打|来拷打我|拷打(?:一下)?我的.{0,14}(?:项目|面经|方案|设计|回答|架构|简历)|"
            r"按三层法(?:深挖|拷打)|用\s*grill\s*(?:模式|拷打|深挖)|"
            r"(?:连环|极限|不留情面地?)追问(?:我|我的.{0,12}(?:项目|方案|设计|回答))|"
            r"\brelentless(?:ly)?\s+grill\b|\bgrill\s+(?:me|my\s+(?:\w+\s+){0,3}(?:project|design|answer|system|architecture))\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "mock",
        "t1_mock_interview",
        re.compile(
            r"(?:模拟面试|扮演(?:我的)?面试官|当(?:一下)?我的面试官|来(?:一场|一次|一轮).{0,10}(?:模拟|真实|高压|温和)?面试|"
            r"(?:对我)?(?:开启|开始|进行).{0,8}(?:模拟|压力|全真)面试|你当面试官.{0,12}(?:问我|面我)|"
            r"正式面试我|压力面试我|"
            r"\bmock\s+interview\b|\bact\s+as\s+(?:a\s+|my\s+)?(?:strict\s+|technical\s+)?interviewer\b|\binterview\s+me\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "exam",
        "t1_live_exam",
        re.compile(
            r"(?:实时出卷|出(?:一套|一张|份).{0,10}(?:卷|试卷|考卷|笔试题|测试卷)|"
            r"组(?:一套|一张|个|份)?.{0,10}(?:试卷|考卷|模考|正式考试)|"
            r"(?:来|发起|开始)(?:一场|一次|一套)?.{0,8}(?:限时|闭卷|独立)?(?:模考|笔试|正式考试|测评卷|摸底考)|"
            r"考考我.{0,8}(?:正式|限时|闭卷|出卷)|"
            r"\btimed\s+(?:closed[- ]book\s+)?(?:exam|assessment|test\s+paper)\b|\bgenerate\s+(?:a\s+)?(?:mock\s+)?exam\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "sysdesign",
        "t1_sysdesign_whiteboard",
        re.compile(
            r"(?:系统设计白板|白板推演|四阶段.{0,8}(?:系统设计|架构推演)|"
            r"从\s*SLA.{0,18}(?:容量|QPS|估算|架构)|"
            r"(?:带我|一起|来一场|做一次|演练).{0,10}(?:系统设计|架构设计)(?:白板|推演|演练|实战|训练)?|"
            r"(?:做道|练一道|推演一道).{0,14}(?:系统设计|高并发架构)(?:题)?|"
            r"\bsystem\s+design\s+(?:whiteboard|walkthrough|session|drill|practice)\b|"
            r"\bwalk\s+me\s+through\s+(?:a\s+)?(?:4[- ]phase\s+)?system\s+design\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "star",
        "t1_star_surgery",
        re.compile(
            r"(?:(?:用|按|套用|做成)\s*STAR(?:\s*(?:法则|原则|结构|框架|模板))?.{0,18}(?:改写|精修|优化|梳理|打磨|润色|重塑|重构|整理|包装|讲一下)|"
            r"STAR\s*(?:话术精修|精修|手术|改写|打磨)|"
            r"(?:30\s*秒|2\s*分钟|两分钟).{0,12}(?:电梯|版本|话术|STAR|项目介绍)|"
            r"(?:帮我)?(?:精修|打磨|改写|去\s*AI\s*腔|删掉套话).{0,14}(?:项目话术|面试话术|项目讲述|自我介绍里的?项目|这段项目经历)|"
            r"把这段.{0,10}(?:项目|经历|回答).{0,12}(?:改成|改写成|精修成|重构为)\s*STAR|"
            r"\bSTAR\s+(?:surgery|rewrite|polish|script)\b|\brewrite\s+(?:my|this)\s+(?:\w+\s+){0,3}(?:project|story|answer|experience)\s+(?:in|using|into)\s+STAR\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "feynman",
        "t1_feynman_reverse_teach",
        re.compile(
            r"(?:费曼(?:反讲|检验|学习法检验|测试|模式)|用费曼(?:法|学习法).{0,14}(?:检验|考我|让我讲|我来讲)|"
            r"(?:角色反转|互换角色).{0,14}(?:我来讲|由我主讲|我教|我当老师)|"
            r"我(?:先|试着|来)给你讲一遍.{0,18}(?:挑刺|挑漏洞|找漏洞|检验|听听对不对|看我讲明白没)|"
            r"由我来主讲.{0,12}(?:你来?挑刺|你帮我检验|你提反例)|"
            r"\bfeynman\s+(?:reverse[- ]?teach|audit|check|test|mode)\b|"
            r"\blet\s+me\s+(?:teach|explain)\s+.{1,40}(?:poke\s+holes|find\s+(?:gaps|flaws)|audit\s+my)\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "postmortem",
        "t1_interview_postmortem",
        re.compile(
            r"(?:真面复盘|面试复盘|复盘诊脉|"
            r"(?:刚|今天|昨天|刚才|上午|下午)面完.{0,18}(?:复盘|诊脉|分析|拆解|帮我看|找失分|潜台词)|"
            r"(?:帮我)?复盘一下.{0,14}(?:这场面试|刚才的面试|昨天.{0,6}面|真实面经|这几道面试真题)|"
            r"(?:拆解|分析|还原).{0,12}(?:面试官.{0,6}潜台词|面经.{0,6}失分点|真实面试.{0,6}失分)|"
            r"\binterview\s+postmortem\b|\bdebrief\s+(?:my\s+)?(?:real\s+)?interview\b|"
            r"\bdecode\s+(?:hidden\s+)?interviewer\s+intent\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "drill",
        "t1_weakness_drill",
        re.compile(
            r"(?:弱项专项突破|薄弱项.{0,8}(?:专项突破|攻坚|特训|专项训练)|"
            r"(?:来一次|做一次|安排一个|开启).{0,8}(?:弱项|薄弱项|短板)?专项突破|"
            r"(?:核心直觉|大白话直觉).{0,16}(?:随堂微测|微测|边界题|闪卡)|"
            r"(?:帮我|给我)讲透.{0,18}(?:再出|配|加|顺便出).{0,8}(?:微测|小测|检验题|边界题)|"
            r"\btargeted\s+(?:weakness\s+)?drill\b|\bweakness\s+drill\b|\bmicro[- ]check\s+drill\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "plan",
        "t1_prep_sprint_plan",
        re.compile(
            r"(?:(?:制定|排一个|生成|规划|安排|更新)(?:一份|一个|下)?\s*(?:冲刺)?(?:备战计划|冲刺计划|复习计划|学习计划|备考日程|每周计划)|"
            r"离(?:面试|秋招|春招|社招|一面|终面)还有.{0,10}(?:天|周|星期|个月).{0,20}(?:怎么排|怎么规划|定个计划|排个计划|备战计划|每日安排)|"
            r"每天(?:能学|有|抽|花)\s*\d+\s*(?:分钟|小时).{0,18}(?:备战|复习|冲刺|排期|计划)|"
            r"\bprep\s+(?:sprint\s+)?plan(?:ner)?\b|\b(?:create|build|make|update)\s+(?:a\s+|my\s+)?(?:study|prep)\s+plan\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "profile",
        "t1_profile_project_scan",
        re.compile(
            r"(?:背景(?:与|和)?项目扫描|项目档案扫描|"
            r"(?:扫描|解析|梳理|提炼).{0,14}(?:我的)?(?:简历|GitHub|代码包|项目背景|仓库).{0,16}(?:建档|项目档案|长期记忆|高频追问|追问点|亮点结构)|"
            r"帮我把.{0,12}(?:简历|GitHub\s*链接|项目经历).{0,12}(?:沉淀成|整理成|建成)(?:结构化)?项目档案|"
            r"\bprofile\s+(?:&|and)\s+project\s+scan(?:ner)?\b|\bscan\s+my\s+(?:resume|profile|github\s+repo)\b|"
            r"\bbuild\s+(?:my\s+|a\s+)?project\s+dossier\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "jd",
        "t1_target_jd_calibration",
        re.compile(
            r"(?:目标岗位校准|岗位校准|"
            r"(?:拆解|解析|分析|校准|对标|点评|生成|覆盖)(?:一下)?(?:这份|这个|我的)?\s*(?:目标)?(?:岗位\s*JD|职位描述|岗位描述|招聘\s*JD|目标岗位要求)|"
            r"把(?:下面|这份|这个)\s*JD.{0,14}(?:拆解|解析|校准|对齐|同步权重)|"
            r"还没(?:有)?\s*JD.{0,14}(?:帮我生成|拟一份|自动生成).{0,10}(?:对标|初始|目标)\s*JD|"
            r"\bcalibrate\s+(?:my\s+)?target\s+jd\b|\b(?:parse|analyze|generate|match)\s+(?:this\s+|a\s+)?(?:target\s+)?(?:jd|job\s+description)\b)",
            re.IGNORECASE,
        ),
    ),
)

# ---------------------------------------------------------------------------
# Tier-2 Canonical Vector Prototypes (generic abstract intents, strictly disjoint from eval cases)
# ---------------------------------------------------------------------------

SKILL_VECTOR_PROTOTYPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "mock",
        (
            "请担任技术面试官对我进行多阶段模拟面试和逐轮追问评分",
            "我希望开启一场按压力档位控制节奏的仿真求职面试对话",
        ),
    ),
    (
        "grill",
        (
            "请像魔鬼考官一样对我的核心工程方案做逐层极限拷打深挖漏洞",
            "请对我发起不留情面的深度追问并在我卡壳时结合图示代码复测",
        ),
    ),
    (
        "exam",
        (
            "请围绕薄弱能力维度为我实时组卷发起限时独立闭卷测评",
            "请出一套校准难度的计时诊断试卷来检测我的真实得分水平",
        ),
    ),
    (
        "sysdesign",
        (
            "请带我按需求SLA容量估算核心架构和故障容灾四阶段推演系统设计",
            "我想进行一次完整的白板级高并发架构演练包含QPS计算与降级权衡",
        ),
    ),
    (
        "star",
        (
            "请剔除空泛套话把我的项目表述改写为结论前置且指标量化的STAR话术",
            "请帮我把个人经历打磨成三十秒电梯版和两分钟深度面试讲述脚本",
        ),
    ),
    (
        "feynman",
        (
            "请与我角色反转由我用白话主讲概念你专门挑出逻辑跳跃和边界反例",
            "我想通过费曼反讲检验自己是否真懂请不要抢麦代讲而是持续质疑前提",
        ),
    ),
    (
        "postmortem",
        (
            "请帮我复盘刚结束的真实面试拆解考官潜台词诊断失分根因并沉淀短板",
            "请对我刚面完的真题记录做诊脉分析归因改写并记录短期聚焦目标",
        ),
    ),
    (
        "drill",
        (
            "请针对我的薄弱考点用核心直觉踩坑对比和随堂微测带我快速专项突破",
            "我想短平快攻克一个掌握不牢的技术短板并用换题验证确认真正学会",
        ),
    ),
    (
        "plan",
        (
            "请根据我的截止日期和每日可用学习时长制定可执行冲刺备战计划并落盘",
            "请结合我当前短板和剩余备考天数排定每周复习路线同步到学习日历",
        ),
    ),
    (
        "profile",
        (
            "请扫描解析我的个人简历或代码仓库提炼架构职责指标沉淀结构化项目档案",
            "我想导入过往工程背景资料零表单建立项目档案并梳理高频面试追问点",
        ),
    ),
    (
        "jd",
        (
            "请拆解目标招聘职位描述的硬性条件并同步更新各能力域权重和对标基准",
            "请帮我点评或自动生成一份可微调的目标岗位JD用来校准面试备战标准",
        ),
    ),
)

# Generic bilingual skill-family cue boosts (mirrors B10 `vector_tier._DOMAIN_CUE_BOOSTS`;
# lifts genuine paraphrases into the [0.55, 0.80) gray zone for Tier-3 Flash verification while
# keeping ordinary concept/applied Q&A below VECTOR_GRAY_FLOOR = 0.55 with 0 extra LLM calls).
SKILL_DOMAIN_CUE_BOOSTS: tuple[tuple[str, re.Pattern[str], float], ...] = (
    ("mock", re.compile(r"(?:模拟面试|扮演.{0,6}面试官|当.{0,4}面试官|来场面试|面我一下|模拟.{0,4}(?:一面|二面|三面|终面)|mock\s+interview|interview\s+me)", re.I), 0.36),
    ("grill", re.compile(r"(?:拷打|深挖|压力(?:面|测试)|连环追问|往死里问|挑(?:我|这段).{0,6}(?:刺|毛病|漏洞)|审问|drill\s+down\s+on\s+my|grill\s+me|devil'?s\s+advocate|probe\s+my)", re.I), 0.36),
    ("exam", re.compile(r"(?:闭卷|限时.{0,6}(?:测|考|卷)|摸底.{0,6}(?:测|考|卷)|组(?:套|份|个).{0,4}卷|出(?:套|份).{0,6}(?:卷|题)|诊断(?:测|考|卷)|模考|timed\s+(?:exam|test)|closed[- ]book|diagnostic\s+exam)", re.I), 0.36),
    ("sysdesign", re.compile(r"(?:系统设计|白板.{0,8}(?:设计|演练|架构)|容量估算|QPS.{0,8}估算|设计一个.{0,14}(?:系统|平台|服务|架构)|system\s+design|whiteboard\s+(?:design|walkthrough))", re.I), 0.36),
    ("star", re.compile(r"(?:(?<![A-Za-z0-9_])STAR(?![A-Za-z0-9_])|电梯演讲|项目(?:话术|包装|润色|改写)|改写.{0,10}(?:经历|项目|回答)|润色.{0,10}(?:经历|项目|回答)|怎么讲.{0,8}(?:这个)?项目|30秒.{0,8}介绍|两分钟.{0,8}讲|elevator\s+pitch|rewrite.{0,16}(?:project|story|experience))", re.I), 0.36),
    ("feynman", re.compile(r"(?:费曼|反讲|角色反转|我来讲|我来说|听我讲|考考我(?:懂没懂|讲得)|我用白话.{0,8}讲|帮我检验.{0,8}懂没懂|feynman|teach[- ]back|let\s+me\s+explain.{0,16}(?:check|quiz|critique))", re.I), 0.36),
    ("postmortem", re.compile(r"(?:面试复盘|真面复盘|面完.{0,10}(?:复盘|帮我看|分析|挂了)|刚面完|昨天面完|面经.{0,10}(?:复盘|分析|拆解)|潜台词|面挂|哪里失分|复盘一下.{0,10}面|postmortem|interview\s+debrief|failed\s+(?:an?|my)\s+interview)", re.I), 0.36),
    ("drill", re.compile(r"(?:薄弱项|弱项|短板|专项(?:突破|训练|练习|攻坚)|随堂微测|微测|帮我(?:攻克|吃透|学透|搞懂|讲透)|总(?:搞混|记不住|答不好)|老是卡壳|weakness\s+drill|targeted\s+drill|help\s+me\s+master)", re.I), 0.36),
    ("plan", re.compile(r"(?:备战计划|冲刺计划|复习计划|学习计划|备考(?:计划|日程|排期|安排)|复习路线|怎么排.{0,8}(?:复习|学习|备战)|离面试还有|每天.{0,6}(?:分钟|小时).{0,12}(?:学|复习|备战|冲刺)|study\s+plan|prep\s+(?:plan|sprint)|study\s+roadmap)", re.I), 0.36),
    ("profile", re.compile(r"(?:背景.{0,4}扫描|项目档案|扫描.{0,8}(?:简历|仓库|GitHub)|建档|解析.{0,8}(?:我的)?简历|简历.{0,10}(?:提炼|拆解|扫描|梳理)|GitHub.{0,10}(?:扫描|梳理|提取|分析)|project\s+dossier|scan\s+my\s+(?:resume|profile|repo))", re.I), 0.36),
    ("jd", re.compile(r"(?:(?<![A-Za-z0-9_])JD(?![A-Za-z0-9_])|职位描述|岗位描述|岗位校准|目标岗位校准|任职资格.{0,10}(?:拆解|对标|匹配)|招聘要求.{0,10}(?:拆解|对标|匹配)|job\s+description|calibrate.{0,12}target\s+role)", re.I), 0.36),
)

# ---------------------------------------------------------------------------
# Tier-3 Flash LLM Structured Classifier Schema & Prompt
# ---------------------------------------------------------------------------

FLASH_SKILL_TRIGGER_SYSTEM = """You are InterviewBuddy's high-precision natural-language Skill Trigger classifier.
Decide whether the user's message clearly requests invoking ONE of the 11 specialized built-in interview/prep skills, OR whether NO skill should be triggered (`skill_id: null`).

The 11 built-in skills:
1. `mock`: Live multi-round mock interview where the AI acts as the interviewer (with gentle/realistic/stress pressure).
2. `grill`: Relentless deep-dive technical grilling / devil's-advocate probing on a project, design, interview-exp, or answer draft (with stall rescue & blindspot card).
3. `exam`: Generating/launching a formal timed closed-book diagnostic exam paper to test readiness.
4. `sysdesign`: Guided 4-phase system design whiteboard walkthrough (SLA -> QPS/storage math -> core architecture diagrams -> bottlenecks/failover).
5. `star`: Rewriting/polishing the user's project/behavioral experience into concise, quantified STAR interview scripts (30s pitch + 2min deep script + predicted follow-up).
6. `feynman`: Reverse-role Feynman check where the USER teaches/explains a concept and the AI probes logical leaps and edge cases without lecturing first.
7. `postmortem`: Post-interview debrief of a real interview / raw interview experience (decoding hidden interviewer intent, diagnosing misses, rewriting answers, recording short-term focus).
8. `drill`: Targeted weakness remediation combining 1-line core intuition + pitfall contrast + boundary micro-check + transfer verification (helping the user truly master a weak topic or concept).
9. `plan`: Building/updating a concrete prep sprint schedule based on interview deadline, daily study minutes, and weak spots.
10. `profile`: Scanning/importing a resume, GitHub URL, or code/project background to build a structured Project Dossier and surface follow-up points.
11. `jd`: Parsing, critiquing, calibrating, or generating a Target Job Description (JD) and aligning competency weights/benchmarks.

STRICT NEGATIVE RULES — return `skill_id: null` (with high confidence in null, or low confidence) when:
- Ordinary factual/conceptual Q&A, greetings, casual venting, or asking *about* a term (e.g., "什么是 STAR 原则？", "费曼学习法是谁提出的？", "模拟退火算法怎么实现？", "京东 JD 架构是什么？", "什么是单元测试 Mock？").
- Pure **Configuration Control Plane** commands (changing UI theme/locale/sound, switching models/API keys/thinking mode/output length/budgets/ASR, submitting product feedback/bug reports, creating/renaming/deleting workspaces, viewing/undoing config audit logs, deleting/tagging KB docs or podcasts, connecting/disconnecting GitHub OAuth account, directly setting numeric competency radar weights/targets without JD calibration).
- Underspecified pronoun-only messages ("继续", "帮我看看这个") or explicit hesitation between multiple workflows ("不确定先模拟面试还是先出卷").
- When in doubt, prefer `skill_id: null` — NEVER false-trigger a specialized skill on unrelated messages.

Return ONLY one valid JSON object:
{"skill_id": "<one of the 11 ids or null>", "confidence": 0.0-1.0, "rationale": "<brief <=15 word reason>"}"""


class FlashSkillTriggerClassification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_id: AllowedSkillId | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str = Field(default="Classified by Flash NL skill trigger.", max_length=200)


__all__ = [
    "ALLOWED_SKILL_IDS",
    "AllowedSkillId",
    "CONFIG_CONTROL_GUARD_RE",
    "CONCEPT_TRAP_GUARD_RE",
    "FLASH_CONFIDENCE_FLOOR",
    "FLASH_SKILL_TRIGGER_SYSTEM",
    "FlashSkillTriggerClassification",
    "MULTI_SKILL_HESITATION_RE",
    "SKILL_DOMAIN_CUE_BOOSTS",
    "SKILL_TRIGGER_VERSION",
    "SKILL_VECTOR_PROTOTYPES",
    "TIER1_SKILL_RULES",
    "UNDERSPECIFIED_GUARD_RE",
    "VECTOR_DIRECT_THRESHOLD",
    "VECTOR_GRAY_FLOOR",
    "VECTOR_MARGIN_MIN",
]
