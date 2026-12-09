import type { Intent, InterviewerPressure, Role } from "./model";
import sharedSkillSpec from "./builtin_skills_v1.json";

export const SHARED_SKILL_SPEC = sharedSkillSpec;

export type BuiltinSkillId =
  | "mock"
  | "grill"
  | "exam"
  | "sysdesign"
  | "star"
  | "feynman"
  | "postmortem"
  | "drill"
  | "plan"
  | "profile"
  | "jd";

export type BuiltinSkillIconKey =
  | "mic"
  | "flame"
  | "clipboard-check"
  | "network"
  | "sparkles"
  | "graduation-cap"
  | "stethoscope"
  | "target"
  | "calendar"
  | "folder-git"
  | "briefcase";

export interface SkillParamOption {
  value: string;
  labelZh: string;
  labelEn: string;
}

export interface SkillParamSpec {
  key: string;
  labelZh: string;
  labelEn: string;
  defaultValue: string;
  options: readonly SkillParamOption[];
}

export interface BuiltinSkillSpec {
  id: BuiltinSkillId;
  command: `/${BuiltinSkillId}`;
  icon: BuiltinSkillIconKey;
  titleZh: string;
  titleEn: string;
  descriptionZh: string;
  descriptionEn: string;
  defaultRole: Role;
  defaultAction:
    | "explain"
    | "simplify"
    | "example"
    | "project"
    | "mechanism"
    | "why"
    | "diagram"
    | "demo"
    | "interview"
    | "critique"
    | "jd"
    | "improve";
  panelIntent: Intent | null;
  featuredEmptyState: boolean;
  defaultPromptZh: string;
  defaultPromptEn: string;
  params: readonly SkillParamSpec[];
}

export interface PressureIntentMatch {
  open_widget: boolean;
  requested_mode?: InterviewerPressure;
}

export const BUILTIN_SKILLS: readonly BuiltinSkillSpec[] = [
  {
    id: "mock",
    command: "/mock",
    icon: "mic",
    titleZh: "模拟面试",
    titleEn: "Mock Interview",
    descriptionZh: "多阶段真实模拟面试，支持压力挡位调节、项目深挖与逐轮评分复盘。",
    descriptionEn:
      "Multi-stage realistic interview with pressure controls, project follow-ups, and rubric scoring.",
    defaultRole: "interviewer",
    defaultAction: "interview",
    panelIntent: null,
    featuredEmptyState: true,
    defaultPromptZh: "请按当前参数开始一场真实技术模拟面试，先简要说明流程再提出第一个问题。",
    defaultPromptEn:
      "Start a realistic technical mock interview with the selected settings. Briefly outline stages, then ask your first question.",
    params: [
      {
        key: "pressure",
        labelZh: "压力",
        labelEn: "Pressure",
        defaultValue: "realistic",
        options: [
          { value: "gentle", labelZh: "温和引导", labelEn: "Gentle" },
          { value: "realistic", labelZh: "真实面试", labelEn: "Realistic" },
          { value: "stress", labelZh: "高压追问", labelEn: "High-Stress" },
        ],
      },
      {
        key: "focus",
        labelZh: "焦点",
        labelEn: "Focus",
        defaultValue: "general",
        options: [
          { value: "general", labelZh: "综合背景", labelEn: "General" },
          { value: "project", labelZh: "项目深挖", labelEn: "Project Deep-Dive" },
        ],
      },
    ],
  },
  {
    id: "grill",
    command: "/grill",
    icon: "flame",
    titleZh: "极限追问拷打 (Grill Me)",
    titleEn: "Relentless Grill Me",
    descriptionZh: "沿着决策树无情拷打项目选型、数据量级、故障降级与个人贡献，直到堵死每个盲区。",
    descriptionEn:
      "Relentless decision-tree adversarial probing across tradeoffs, scale, failover, and ownership.",
    defaultRole: "interviewer",
    defaultAction: "interview",
    panelIntent: null,
    featuredEmptyState: true,
    defaultPromptZh: "请开启极限追问拷打模式，沿着选型权衡、量化规模、故障降级与个人贡献向我发问。",
    defaultPromptEn:
      "Start relentless Grill Me mode. Probe my tradeoffs, scale metrics, failure modes, and personal ownership one sharp question at a time.",
    params: [
      {
        key: "target",
        labelZh: "拷打对象",
        labelEn: "Target",
        defaultValue: "project",
        options: [
          { value: "project", labelZh: "核心项目", labelEn: "Core Project" },
          { value: "interview_exp", labelZh: "面经刷题", labelEn: "Interview Exp" },
          { value: "design", labelZh: "技术方案", labelEn: "System Design" },
          { value: "answer", labelZh: "作答草稿", labelEn: "Draft Answer" },
        ],
      },
      {
        key: "intensity",
        labelZh: "强度",
        labelEn: "Intensity",
        defaultValue: "deep",
        options: [
          { value: "deep", labelZh: "逐层深挖", labelEn: "Deep Probe" },
          { value: "devil", labelZh: "魔鬼拷打", labelEn: "Devil's Advocate" },
        ],
      },
    ],
  },
  {
    id: "exam",
    command: "/exam",
    icon: "clipboard-check",
    titleZh: "AI 实时出卷",
    titleEn: "AI Live Exam",
    descriptionZh: "围绕能力短板或目标岗位实时组卷，进入无干扰限时独立测评。",
    descriptionEn:
      "Generate a calibrated timed exam targeting competency gaps or target JD requirements.",
    defaultRole: "exam",
    defaultAction: "explain",
    panelIntent: "exam",
    featuredEmptyState: true,
    defaultPromptZh: "请按当前参数为我规划并生成一套限时独立测评试卷，说明考察维度与题型分布。",
    defaultPromptEn:
      "Plan and prepare a calibrated timed exam with the selected parameters, explaining domain coverage and question mix.",
    params: [
      {
        key: "question_count",
        labelZh: "题量",
        labelEn: "Questions",
        defaultValue: "5",
        options: [
          { value: "3", labelZh: "3题", labelEn: "3 Qs" },
          { value: "5", labelZh: "5题", labelEn: "5 Qs" },
          { value: "8", labelZh: "8题", labelEn: "8 Qs" },
        ],
      },
      {
        key: "duration_minutes",
        labelZh: "限时",
        labelEn: "Duration",
        defaultValue: "30",
        options: [
          { value: "20", labelZh: "20分钟", labelEn: "20m" },
          { value: "30", labelZh: "30分钟", labelEn: "30m" },
          { value: "45", labelZh: "45分钟", labelEn: "45m" },
        ],
      },
      {
        key: "focus",
        labelZh: "侧重",
        labelEn: "Focus",
        defaultValue: "gaps",
        options: [
          { value: "gaps", labelZh: "薄弱短板", labelEn: "Competency Gaps" },
          { value: "comprehensive", labelZh: "全维度摸底", labelEn: "Comprehensive" },
        ],
      },
    ],
  },
  {
    id: "sysdesign",
    command: "/sysdesign",
    icon: "network",
    titleZh: "系统设计白板推演",
    titleEn: "System Design Whiteboard",
    descriptionZh: "四阶段架构推演：SLA 澄清 → 容量估算 → 核心架构与内联图示 → 瓶颈与高可用演进。",
    descriptionEn:
      "4-phase architecture coaching: SLA clarification, capacity math, core design diagrams, and failover evolution.",
    defaultRole: "coach",
    defaultAction: "diagram",
    panelIntent: null,
    featuredEmptyState: false,
    defaultPromptZh: "请带我做一道工业级系统设计白板推演，先进入第一阶段的需求与 SLA 澄清。",
    defaultPromptEn:
      "Guide me through an industrial system design whiteboard session, starting with Phase 1 requirements and SLA clarification.",
    params: [
      {
        key: "pace",
        labelZh: "节奏",
        labelEn: "Pace",
        defaultValue: "guided",
        options: [
          { value: "guided", labelZh: "四阶段引导", labelEn: "Guided 4-Phase" },
          { value: "free", labelZh: "自由白板", labelEn: "Freeform" },
        ],
      },
      {
        key: "scale",
        labelZh: "规模",
        labelEn: "Scale",
        defaultValue: "1m_dau",
        options: [
          { value: "1m_dau", labelZh: "百万 DAU", labelEn: "1M DAU" },
          { value: "100m_dau", labelZh: "亿级 DAU", labelEn: "100M DAU" },
        ],
      },
    ],
  },
  {
    id: "star",
    command: "/star",
    icon: "sparkles",
    titleZh: "高分话术精修",
    titleEn: "STAR Answer Surgery",
    descriptionZh: "剔除套话与 AI 腔，改写为结论前置、指标量化、个人决策清晰的 30 秒/2 分钟高分版本。",
    descriptionEn:
      "Strip filler into conclusion-first, metric-quantified 30s/2min scripts plus predicted first follow-up.",
    defaultRole: "resume",
    defaultAction: "project",
    panelIntent: null,
    featuredEmptyState: false,
    defaultPromptZh: "请帮我用 STAR 高分话术精修我的项目经历，输出 30 秒电梯版、2 分钟深度版与预测追问。",
    defaultPromptEn:
      "Refine my project story using STAR Surgery into a 30s pitch, a 2min metric-backed script, and predicted first follow-up.",
    params: [
      {
        key: "lens",
        labelZh: "视角",
        labelEn: "Lens",
        defaultValue: "tech_depth",
        options: [
          { value: "tech_depth", labelZh: "技术深度", labelEn: "Tech Depth" },
          { value: "leadership_impact", labelZh: "主导与业务影响", labelEn: "Leadership & Impact" },
        ],
      },
    ],
  },
  {
    id: "feynman",
    command: "/feynman",
    icon: "graduation-cap",
    titleZh: "费曼反讲检验",
    titleEn: "Feynman Reverse-Teach",
    descriptionZh: "角色反转由你主讲概念，AI 专挑逻辑跳跃、隐含前提与边界反例做检验。",
    descriptionEn:
      "Reverse-role audit where you teach the concept and AI probes logical leaps and edge cases.",
    defaultRole: "coach",
    defaultAction: "critique",
    panelIntent: null,
    featuredEmptyState: false,
    defaultPromptZh: "请开启费曼反讲检验模式：由我来讲解技术概念，你挑出逻辑跳跃与边界反例。",
    defaultPromptEn:
      "Start Feynman Reverse-Teach mode: I will explain the concept while you probe logical leaps and edge cases.",
    params: [
      {
        key: "rigor",
        labelZh: "严格度",
        labelEn: "Rigor",
        defaultValue: "intuition",
        options: [
          { value: "intuition", labelZh: "核心直觉", labelEn: "Intuition" },
          { value: "internals_edge", labelZh: "底层与边界反例", labelEn: "Internals & Edge" },
        ],
      },
    ],
  },
  {
    id: "postmortem",
    command: "/postmortem",
    icon: "stethoscope",
    titleZh: "真面复盘诊脉",
    titleEn: "Interview Postmortem",
    descriptionZh: "拆解真实面经背后的面试官潜台词，诊断失分点、沉淀高价值真题并写入近期工作聚焦。",
    descriptionEn:
      "Decode hidden interviewer intent, diagnose missed rubrics, curate key questions, and save WorkingFocus.",
    defaultRole: "analyst",
    defaultAction: "critique",
    panelIntent: null,
    featuredEmptyState: false,
    defaultPromptZh: "请帮我做一次真实面试复盘诊脉，还原面试官潜台词、定位失分根因并标出高价值真题。",
    defaultPromptEn:
      "Run a real interview postmortem: decode interviewer intent, diagnose missed rubrics, and flag high-value questions.",
    params: [
      {
        key: "auto_curate",
        labelZh: "真题沉淀",
        labelEn: "Auto-Curate",
        defaultValue: "true",
        options: [
          { value: "true", labelZh: "自动提炼真题", labelEn: "Auto-Curate" },
          { value: "false", labelZh: "仅复盘诊断", labelEn: "Analysis Only" },
        ],
      },
    ],
  },
  {
    id: "drill",
    command: "/drill",
    icon: "target",
    titleZh: "弱项专项突破",
    titleEn: "Targeted Weakness Drill",
    descriptionZh: "针对薄弱能力域展开“核心直觉 + 随堂微测 + 闪卡记忆 + 独立迁移验证”闭环训练。",
    descriptionEn:
      "Focused remediation combining core intuition, micro-check, flashcards, and independent transfer check.",
    defaultRole: "coach",
    defaultAction: "explain",
    panelIntent: "practice",
    featuredEmptyState: false,
    defaultPromptZh: "请根据我当前最薄弱的能力域，开始一轮短平快的专项突破训练。",
    defaultPromptEn:
      "Start a focused weakness drill targeting my largest current competency gap.",
    params: [
      {
        key: "mode",
        labelZh: "模式",
        labelEn: "Mode",
        defaultValue: "teach_quiz",
        options: [
          { value: "teach_quiz", labelZh: "精讲 + 微测", labelEn: "Teach & Quiz" },
          { value: "flashcard", labelZh: "闪卡记忆", labelEn: "Flashcard" },
          { value: "retest", labelZh: "换题复测", labelEn: "Transfer Retest" },
        ],
      },
    ],
  },
  {
    id: "plan",
    command: "/plan",
    icon: "calendar",
    titleZh: "制定备战计划",
    titleEn: "Prep Sprint Planner",
    descriptionZh: "用自然语言设定冲刺截止日期、每日学习时长与攻坚重点，实时同步备战日历。",
    descriptionEn:
      "Set deadlines, daily study budgets, and focus domains in natural language synced to your calendar.",
    defaultRole: "coach",
    defaultAction: "explain",
    panelIntent: "plan",
    featuredEmptyState: true,
    defaultPromptZh: "请结合我当前的能力差距与已设定的备战周期，帮我制定可执行的每日备战计划。",
    defaultPromptEn:
      "Build an actionable daily prep schedule based on my current competency gaps and selected sprint parameters.",
    params: [
      {
        key: "horizon_days",
        labelZh: "周期",
        labelEn: "Horizon",
        defaultValue: "14",
        options: [
          { value: "7", labelZh: "7天冲刺", labelEn: "7d Sprint" },
          { value: "14", labelZh: "14天备战", labelEn: "14d Prep" },
          { value: "30", labelZh: "30天系统", labelEn: "30d Deep" },
        ],
      },
      {
        key: "daily_minutes",
        labelZh: "每日时长",
        labelEn: "Daily Budget",
        defaultValue: "90",
        options: [
          { value: "45", labelZh: "45分钟", labelEn: "45m" },
          { value: "90", labelZh: "90分钟", labelEn: "90m" },
          { value: "120", labelZh: "120分钟", labelEn: "120m" },
        ],
      },
    ],
  },
  {
    id: "profile",
    command: "/profile",
    icon: "folder-git",
    titleZh: "背景与项目扫描",
    titleEn: "Profile & Project Scanner",
    descriptionZh: "支持 GitHub/Gitee/GitLab/GitCode、LinkedIn/Boss直聘/猎聘/脉脉文本或简历 PDF/ZIP 零表单导入项目档案与长期记忆。",
    descriptionEn:
      "Import projects from GitHub/Gitee/GitLab/GitCode, LinkedIn/job-site text, or local resume/ZIP into Project Dossiers & Long-Term Memory.",
    defaultRole: "resume",
    defaultAction: "project",
    panelIntent: null,
    featuredEmptyState: false,
    defaultPromptZh: "请带我导入我的项目档案，我可以提供 GitHub/Gitee/GitLab 仓库链接、粘贴 LinkedIn/Boss直聘/简历项目经历，或上传 PDF/ZIP。",
    defaultPromptEn:
      "Help me import my projects via a GitHub/Gitee/GitLab URL, pasted LinkedIn/resume experience text, or an uploaded PDF/ZIP.",
    params: [
      {
        key: "scan_mode",
        labelZh: "扫描模式",
        labelEn: "Scan Mode",
        defaultValue: "full_dossier",
        options: [
          { value: "full_dossier", labelZh: "完整项目档案", labelEn: "Full Dossier" },
          { value: "memory_sync", labelZh: "同步长期记忆", labelEn: "Memory Sync" },
        ],
      },
    ],
  },
  {
    id: "jd",
    command: "/jd",
    icon: "briefcase",
    titleZh: "目标岗位校准",
    titleEn: "Target JD Calibration",
    descriptionZh: "自动生成、拆解点评或覆盖目标岗位 JD，同步更新各能力域权重与对标基准。",
    descriptionEn:
      "Generate, critique, or overwrite your Target JD and competency level baselines.",
    defaultRole: "resume",
    defaultAction: "jd",
    panelIntent: "jd",
    featuredEmptyState: false,
    defaultPromptZh: "请帮我校准目标岗位 JD 与各能力域权重基准；如我未粘贴 JD，请按选定职级生成初始对标方案。",
    defaultPromptEn:
      "Calibrate my Target JD and competency domain weights; if no JD is pasted, propose an editable baseline for the selected seniority.",
    params: [
      {
        key: "seniority",
        labelZh: "职级",
        labelEn: "Seniority",
        defaultValue: "senior",
        options: [
          { value: "mid", labelZh: "中级 Mid", labelEn: "Mid" },
          { value: "senior", labelZh: "高级 Senior", labelEn: "Senior" },
          { value: "staff", labelZh: "专家 Staff", labelEn: "Staff" },
        ],
      },
    ],
  },
];

const BUILTIN_SKILLS_BY_ID: Readonly<Record<string, BuiltinSkillSpec>> = Object.fromEntries(
  BUILTIN_SKILLS.map((skill) => [skill.id, skill]),
);

const FEATURED_IDS: readonly BuiltinSkillId[] = ["mock", "grill", "exam", "plan"];

export const FEATURED_EMPTY_SKILLS: readonly BuiltinSkillSpec[] = FEATURED_IDS.map(
  (id) => BUILTIN_SKILLS_BY_ID[id],
).filter(Boolean);

const BUILTIN_SKILLS_BY_COMMAND: Readonly<Record<string, BuiltinSkillSpec>> = Object.fromEntries(
  BUILTIN_SKILLS.map((skill) => [skill.command.replace(/^\/+/, "").toLowerCase(), skill]),
);

const LEADING_SLASH_SKILL_RE = new RegExp(sharedSkillSpec.leading_slash_token_pattern, "i");
const ROLE_PRIORITY: Readonly<Record<string, number>> = sharedSkillSpec.role_priority;
const INCOMPATIBLE_SKILLS: Readonly<Record<string, readonly string[]>> =
  sharedSkillSpec.incompatible_skills;

export function getBuiltinSkill(id?: string | null): BuiltinSkillSpec | undefined {
  if (!id) return undefined;
  const key = id.trim().toLowerCase().replace(/^\/+/, "");
  return BUILTIN_SKILLS_BY_ID[key] ?? BUILTIN_SKILLS_BY_COMMAND[key];
}

export function areSkillsIncompatible(skillA: string, skillB: string): boolean {
  if (skillA === skillB) return false;
  const listA = INCOMPATIBLE_SKILLS[skillA] ?? [];
  const listB = INCOMPATIBLE_SKILLS[skillB] ?? [];
  return listA.includes(skillB) || listB.includes(skillA);
}

export function normalizeCompatibleSkills(skills: readonly BuiltinSkillSpec[]): {
  kept: BuiltinSkillSpec[];
  dropped: BuiltinSkillSpec[];
} {
  const kept: BuiltinSkillSpec[] = [];
  const dropped: BuiltinSkillSpec[] = [];
  const seen = new Set<string>();
  for (const sk of skills) {
    if (seen.has(sk.id)) continue;
    seen.add(sk.id);
    if (kept.some((existing) => areSkillsIncompatible(sk.id, existing.id))) {
      dropped.push(sk);
    } else {
      kept.push(sk);
    }
  }
  return { kept, dropped };
}

export function toggleCompatibleSkills(
  current: readonly BuiltinSkillSpec[],
  target: BuiltinSkillSpec,
): BuiltinSkillSpec[] {
  if (current.some((s) => s.id === target.id)) {
    return current.filter((s) => s.id !== target.id);
  }
  return [...current.filter((s) => !areSkillsIncompatible(s.id, target.id)), target];
}

export function resolveCoordinatedSkillRole(
  skills: readonly BuiltinSkillSpec[],
  fallback: Role = "coach",
): Role {
  if (!skills.length) return fallback;
  return skills.reduce<Role>(
    (best, cur) =>
      (ROLE_PRIORITY[cur.defaultRole] ?? 0) > (ROLE_PRIORITY[best] ?? 0) ? cur.defaultRole : best,
    skills[0].defaultRole,
  );
}

export function extractSlashSkillsFromText(raw: string): {
  skillIds: BuiltinSkillId[];
  skills: BuiltinSkillSpec[];
  cleanedText: string;
} {
  let rest = (raw || "").trim();
  if (!rest || !rest.startsWith("/")) {
    return { skillIds: [], skills: [], cleanedText: rest };
  }
  const seen = new Set<string>();
  const skills: BuiltinSkillSpec[] = [];
  while (rest.startsWith("/")) {
    const match = LEADING_SLASH_SKILL_RE.exec(rest);
    if (!match) break;
    const spec = getBuiltinSkill(match[1]);
    if (!spec) break;
    if (!seen.has(spec.id)) {
      seen.add(spec.id);
      skills.push(spec);
    }
    rest = rest.slice(match[0].length).trimStart();
  }
  return {
    skillIds: skills.map((s) => s.id),
    skills,
    cleanedText: rest,
  };
}

export function getDefaultSkillParams(skill: BuiltinSkillSpec): Record<string, string> {
  const out: Record<string, string> = {};
  for (const param of skill.params) {
    out[param.key] = param.defaultValue;
  }
  return out;
}

const PRESSURE_INTENT_RE =
  /(?:调整|调节|修改|切换|设置|把).{0,14}(?:面试官)?压力(?:挡位|档位|模式|强度)?|(?:调成|切成|设为).{0,6}(?:高压|温和|真实)(?:面试|模式)?|(?:adjust|change|set).{0,12}(?:interviewer\s+)?pressure/i;

export function matchPressureIntent(raw: string): PressureIntentMatch | null {
  const text = (raw || "").trim();
  if (!text || !PRESSURE_INTENT_RE.test(text)) return null;
  const low = text.toLowerCase();
  let requestedMode: InterviewerPressure | undefined;
  if (/(?:高压|压力大|严厉|魔鬼|stress|hard)/i.test(low)) {
    requestedMode = "stress";
  } else if (/(?:温和|轻松|柔和|gentle|easy)/i.test(low)) {
    requestedMode = "gentle";
  } else if (/(?:真实|标准|正常|realistic)/i.test(low)) {
    requestedMode = "realistic";
  }
  return requestedMode ? { open_widget: true, requested_mode: requestedMode } : { open_widget: true };
}
