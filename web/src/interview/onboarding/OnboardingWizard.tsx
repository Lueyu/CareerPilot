import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  authApi,
  type IndustryCategoryItem,
  type LlmPresetItem,
  type SeniorityLevelItem,
  type StarterPackPayload,
} from '../../api/auth';
import { useLocale } from '../../i18n';
import { BrandEmblem } from '../kit/BrandEmblem';
import { EvidenceGauge, type GaugeDomain } from '../kit/EvidenceGauge';
import { Icon } from '../kit/Icon';
import { useOnboarding } from './OnboardingContext';

const HONEST_PREVIEW: ReadonlyArray<GaugeDomain> = [
  { key: 'd1', name: '核心专业', current: 4.1, target: 4.0, status: 'PASS' },
  { key: 'd2', name: '案例拆解', current: 4.0, target: 4.0, status: 'PASS' },
  { key: 'd3', name: '数据推演', current: 3.0, target: 4.0, status: 'PARTIAL' },
  { key: 'd4', name: '方案落地', current: 2.4, target: 4.0, status: 'GAP' },
  { key: 'd5', name: '风险权衡', current: null, target: 4.0, status: 'UNKNOWN' },
  { key: 'd6', name: '复盘表达', current: null, target: 4.0, status: 'UNKNOWN' },
];

const FALLBACK_INDUSTRIES: IndustryCategoryItem[] = [
  {
    key: 'tech_ai',
    zh_name: '互联网技术 / AI',
    en_name: 'Tech & AI Engineering',
    zh_desc: '后端、全栈、AI Agent、大模型应用、数据与算法研发',
    en_desc: 'Backend, Full-stack, AI Agent, LLM apps, Data & ML',
    default_practical_format: 'code',
    show_repo_connector: true,
    role_suggestions: [
      { zh: 'AI Agent 应用开发工程师', en: 'AI Agent Application Engineer' },
      { zh: '后端 / 分布式系统工程师', en: 'Backend & Distributed Systems Engineer' },
      { zh: '全栈 / 前端研发工程师', en: 'Full-Stack / Frontend Engineer' },
      { zh: '数据工程 / 算法工程师', en: 'Data / ML Engineer' },
    ],
    focus_directions: [
      { zh: '系统架构与高并发设计', en: 'System Architecture & Concurrency' },
      { zh: 'RAG 与知识检索架构', en: 'RAG & Knowledge Retrieval' },
      { zh: 'Agent 编排与工具调用', en: 'Agent Orchestration & Tooling' },
      { zh: '核心代码实现与工程质量', en: 'Code Implementation & Quality' },
      { zh: '评估体系与线上可观测', en: 'Evaluation & Observability' },
      { zh: '生产稳定性与故障排障', en: 'Reliability & Troubleshooting' },
    ],
  },
  {
    key: 'product_design',
    zh_name: '产品 / 运营 / 设计',
    en_name: 'Product, Growth & Design',
    zh_desc: 'B/C 端产品经理、AI 产品、增长策略运营、UX/交互设计',
    en_desc: 'Product Management, Growth Ops, Commercialization & UX Design',
    default_practical_format: 'case_proposal',
    show_repo_connector: false,
    role_suggestions: [
      { zh: 'B端 / SaaS 产品经理', en: 'B2B / SaaS Product Manager' },
      { zh: 'AI 产品经理', en: 'AI Product Manager' },
      { zh: '增长与策略运营', en: 'Growth & Strategy Operations' },
      { zh: 'UX / 交互设计师', en: 'UX / Interaction Designer' },
    ],
    focus_directions: [
      { zh: '需求洞察与产品定义', en: 'User Insight & Product Definition' },
      { zh: '指标体系与 A/B 实验', en: 'Metrics & A/B Experimentation' },
      { zh: '商业模式与增长漏斗', en: 'Business Model & Growth Funnel' },
      { zh: '业务场景拆解与竞品分析', en: 'Scenario Teardown & Competitive Analysis' },
      { zh: '用户体验与信息架构', en: 'UX & Information Architecture' },
      { zh: '跨团队推进与复盘归因', en: 'Cross-functional Execution & Retro' },
    ],
  },
  {
    key: 'finance_consulting',
    zh_name: '金融 / 投行 / 咨询',
    en_name: 'Finance, IB & Consulting',
    zh_desc: '管理咨询、投行/PE/VC、行研券商、风控与量化分析',
    en_desc: 'Management Consulting, Investment Banking, PE/VC, Research & Risk',
    default_practical_format: 'case_proposal',
    show_repo_connector: false,
    role_suggestions: [
      { zh: '管理咨询顾问', en: 'Management Consultant' },
      { zh: '投行 / PE / VC 分析师', en: 'IB / PE / VC Analyst' },
      { zh: '行业研究员（券商/买方）', en: 'Equity / Industry Researcher' },
      { zh: '金融风控与策略分析师', en: 'Financial Risk & Strategy Analyst' },
    ],
    focus_directions: [
      { zh: 'MECE 商业案例拆解', en: 'MECE Case Structuring' },
      { zh: '财务三表与估值建模', en: 'Financial Statements & Valuation' },
      { zh: '市场规模测算 (Sizing)', en: 'Market Sizing & Estimation' },
      { zh: '行业竞争格局与终局研判', en: 'Competitive Landscape & Moat' },
      { zh: '投融资交易与尽职调查', en: 'Deal Structuring & Due Diligence' },
      { zh: '高管汇报与金字塔表达', en: 'Executive Synthesis & Pyramid Principle' },
    ],
  },
  {
    key: 'marketing_sales',
    zh_name: '市场 / 销售 / 快消',
    en_name: 'Marketing, Sales & FMCG',
    zh_desc: '品牌市场、大客户销售 (KA/ToB)、快消管培、电商与内容营销',
    en_desc: 'Brand Marketing, Enterprise KA Sales, FMCG MT & E-commerce',
    default_practical_format: 'case_proposal',
    show_repo_connector: false,
    role_suggestions: [
      { zh: '大客户销售经理 (ToB/KA)', en: 'Enterprise Account Executive' },
      { zh: '品牌与整合营销经理', en: 'Brand & Integrated Marketing Manager' },
      { zh: '快消管培生', en: 'FMCG Management Trainee' },
      { zh: '电商经营与投放负责人', en: 'E-commerce & Performance Lead' },
    ],
    focus_directions: [
      { zh: '品牌定位与新品 GTM 方案', en: 'Brand Positioning & Go-To-Market' },
      { zh: '大客户商机推进 (SPIN/MEDDIC)', en: 'Enterprise Deal Execution (SPIN/MEDDIC)' },
      { zh: '渠道盘点与销量增长拆解', en: 'Channel Strategy & Revenue Breakdown' },
      { zh: '投放 ROI 测算与转化归因', en: 'Campaign ROI & Attribution' },
      { zh: '商务谈判与客户异议处理', en: 'Negotiation & Objection Handling' },
      { zh: '公关传播与危机应对', en: 'PR Strategy & Crisis Response' },
    ],
  },
  {
    key: 'public_education',
    zh_name: '公考 / 事业编 / 教师',
    en_name: 'Civil Service & Education',
    zh_desc: '公务员/选调生结构化与申论、事业单位综合、高校与 K12 教招',
    en_desc: 'Civil Service Structured Interview, Policy Writing & Teaching',
    default_practical_format: 'case_proposal',
    show_repo_connector: false,
    role_suggestions: [
      { zh: '公务员 / 选调生综合岗', en: 'Civil Service Officer' },
      { zh: '事业单位综合管理岗', en: 'Public Institution Specialist' },
      { zh: 'K12 / 高校学科教师', en: 'K12 / University Educator' },
      { zh: '国央企行政与党建综合岗', en: 'SOE Policy & Administration' },
    ],
    focus_directions: [
      { zh: '综合分析与政策理解', en: 'Policy Analysis & Synthesis' },
      { zh: '申论对策与公文方案写作', en: 'Policy Proposal & Official Writing' },
      { zh: '组织协调与活动统筹', en: 'Organization & Coordination' },
      { zh: '应急处突与现场应变', en: 'Emergency Response & Contingency' },
      { zh: '人际沟通与群众工作', en: 'Public Communication & Service' },
      { zh: '教学设计与试讲答辩', en: 'Instructional Design & Demo Lesson' },
    ],
  },
  {
    key: 'healthcare_bio',
    zh_name: '医疗 / 医药 / 生科',
    en_name: 'Healthcare, Pharma & Biotech',
    zh_desc: '临床研究 CRA/PM、医学事务 MSL、创新药械研发、临床与公卫',
    en_desc: 'Clinical Research, Medical Affairs (MSL), Biotech R&D & Healthcare',
    default_practical_format: 'case_proposal',
    show_repo_connector: false,
    role_suggestions: [
      { zh: '临床研究监查员 / 项目经理 (CRA/CPM)', en: 'Clinical Research Associate / PM' },
      { zh: '医学联络官 (MSL)', en: 'Medical Science Liaison (MSL)' },
      { zh: '创新药 / 医疗器械研发', en: 'Biopharma / MedTech R&D' },
      { zh: '医院临床医师 / 公共卫生', en: 'Clinical Physician / Public Health' },
    ],
    focus_directions: [
      { zh: '临床试验设计与 GCP 合规', en: 'Clinical Trial Design & GCP Compliance' },
      { zh: '疾病机制与循证医学文献解读', en: 'Disease Mechanism & EBM Literature' },
      { zh: '学术传递与 KOL 专家协作', en: 'Scientific Exchange & KOL Engagement' },
      { zh: '药物警戒与质量偏差处理 (CAPA)', en: 'Pharmacovigilance & CAPA' },
      { zh: '真实世界研究与生物统计基础', en: 'Real-World Evidence & Biostatistics' },
      { zh: '医患沟通与临床伦理决策', en: 'Patient Communication & Clinical Ethics' },
    ],
  },
  {
    key: 'hardware_supply',
    zh_name: '硬件 / 制造 / 供应链',
    en_name: 'Hardware, Mfg & Supply Chain',
    zh_desc: '嵌入式硬件、新能源/车企系统、供应链计划采购、精益与质量',
    en_desc: 'Embedded Hardware, EV/Auto Systems, Supply Chain & Quality Eng',
    default_practical_format: 'case_proposal',
    show_repo_connector: false,
    role_suggestions: [
      { zh: '供应链计划与采购经理', en: 'Supply Chain Planning & Procurement' },
      { zh: '嵌入式 / 硬件研发工程师', en: 'Embedded / Hardware Engineer' },
      { zh: '质量工程与精益制造 (QE/IE)', en: 'Quality & Industrial Engineer' },
      { zh: '智能汽车 / 新能源系统工程师', en: 'Smart EV Systems Engineer' },
    ],
    focus_directions: [
      { zh: '产销协同 (S&OP) 与库存周转优化', en: 'S&OP & Inventory Optimization' },
      { zh: '良率爬坡与 8D 质量根因分析', en: 'Yield Ramp & 8D Root-Cause Analysis' },
      { zh: 'BOM 成本控制与供应商寻源管理', en: 'BOM Costing & Supplier Management' },
      { zh: '硬件电路原理与可靠性验证', en: 'Hardware Design & Reliability Validation' },
      { zh: '车规 / 工业安全标准合规', en: 'Automotive / Industrial Safety Standards' },
      { zh: '跨厂区交付排期与断供风险应对', en: 'Multi-plant Delivery & Supply Continuity' },
    ],
  },
  {
    key: 'corporate_functions',
    zh_name: '职能 / 财会 / 法务 / 人力',
    en_name: 'Finance, Legal, HR & PMO',
    zh_desc: '财务 BP/审计税务、公司法务合规、HRBP/OD、项目管理 PMO',
    en_desc: 'FP&A / Audit, Corporate Legal & Compliance, HRBP/OD & PMO',
    default_practical_format: 'case_proposal',
    show_repo_connector: false,
    role_suggestions: [
      { zh: '财务 BP / 经营分析专家', en: 'Finance BP / FP&A Specialist' },
      { zh: '公司法务 / 数据合规顾问', en: 'Corporate Counsel / Compliance' },
      { zh: 'HRBP / 组织发展专家 (OD)', en: 'HRBP / Organization Development' },
      { zh: '战略项目管理专家 (PMO)', en: 'Strategic PMO Lead' },
    ],
    focus_directions: [
      { zh: '业财融合与预算经营偏差分析', en: 'FP&A & Variance Analysis' },
      { zh: '合同架构审查与合规风险防控', en: 'Contract Review & Compliance Risk' },
      { zh: '组织诊断、人才盘点与绩效激励', en: 'Org Diagnosis, Talent Review & Comp' },
      { zh: '内控审计闭环与流程治理', en: 'Internal Controls & Process Governance' },
      { zh: '劳动用工合规与复杂员工关系', en: 'Labor Law & Employee Relations' },
      { zh: '跨部门重点项目治理与干系人协同', en: 'Cross-org PMO & Stakeholder Alignment' },
    ],
  },
];

const FALLBACK_SENIORITY: SeniorityLevelItem[] = [
  { id: 'intern_grad', zh: '实习 / 应届校招', en: 'Intern / New Grad', target_level: 2.5 },
  { id: 'junior_1_3', zh: '初级 · 1-3 年', en: 'Junior · 1-3 YOE', target_level: 3.0 },
  { id: 'senior_3_5', zh: '高级 / 骨干 · 3-5 年', en: 'Senior · 3-5 YOE', target_level: 3.8 },
  { id: 'staff_5_plus', zh: '资深 / 专家 · 5 年+', en: 'Staff / Principal · 5+ YOE', target_level: 4.3 },
  { id: 'lead_mgmt', zh: '管理 / 团队负责人', en: 'Manager / Team Lead', target_level: 4.5 },
];

const FALLBACK_PRESETS: LlmPresetItem[] = [
  { id: 'deepseek', label: 'DeepSeek', provider: 'deepseek', base_url: 'https://api.deepseek.com/v1', default_model: 'deepseek-chat', models: [] },
  { id: 'openai', label: 'OpenAI', provider: 'openai', base_url: 'https://api.openai.com/v1', default_model: 'gpt-4o-mini', models: [] },
  { id: 'anthropic', label: 'Anthropic', provider: 'anthropic', base_url: 'https://api.anthropic.com/v1', default_model: 'claude-3-5-sonnet-latest', models: [] },
  { id: 'gemini', label: 'Gemini', provider: 'gemini', base_url: 'https://generativelanguage.googleapis.com/v1beta/openai', default_model: 'gemini-2.5-flash', models: [] },
  { id: 'custom', label: 'OpenAI 兼容', provider: 'openai', base_url: '', default_model: '', models: [], custom: true },
];

const FORMAT_BADGE_LABELS: Record<string, { zh: string; en: string }> = {
  single_choice: { zh: '单选题', en: 'Single Choice' },
  mcq: { zh: '单选题', en: 'Single Choice' },
  multi_choice: { zh: '多选题', en: 'Multi Choice' },
  fill_blank: { zh: '行内填空', en: 'Fill Blank' },
  spot_bug: { zh: '情境排错', en: 'Trap & Diagnosis' },
  open: { zh: '自由问答', en: 'Open Response' },
  code: { zh: '代码设计', en: 'Code & Design' },
  case_proposal: { zh: '案例推演 / 方案', en: 'Case & Proposal' },
};

export default function OnboardingWizard() {
  const english = useLocale() === 'en';
  const text = (zh: string, en: string) => (english ? en : zh);
  const navigate = useNavigate();
  const { state, refresh, saveProfile, completeWizard, skipWizard } = useOnboarding();

  const industries = state?.industries?.length ? state.industries : FALLBACK_INDUSTRIES;
  const seniorityLevels = state?.seniority_levels?.length ? state.seniority_levels : FALLBACK_SENIORITY;

  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [industryKey, setIndustryKey] = useState<string>('tech_ai');
  const [targetRole, setTargetRole] = useState('AI Agent 应用开发工程师');
  const [targetLevel, setTargetLevel] = useState('senior_3_5');
  const [customLevelLabel, setCustomLevelLabel] = useState('');
  const [jdExcerpt, setJdExcerpt] = useState('');
  const [showJdBox, setShowJdBox] = useState(false);
  const [focusDomains, setFocusDomains] = useState<string[]>([
    '系统架构与高并发设计',
    'RAG 与知识检索架构',
    'Agent 编排与工具调用',
  ]);
  const [customDirectionInput, setCustomDirectionInput] = useState('');
  const [savingStep2, setSavingStep2] = useState(false);

  // Step 3 BYOK state
  const presets = state?.llm.presets?.length ? state.llm.presets : FALLBACK_PRESETS;
  const [selectedPreset, setSelectedPreset] = useState<string>('deepseek');
  const [baseUrl, setBaseUrl] = useState('https://api.deepseek.com/v1');
  const [modelName, setModelName] = useState('deepseek-chat');
  const [apiKey, setApiKey] = useState('');
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [showOverrideForm, setShowOverrideForm] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string; latencyMs?: number } | null>(null);

  // Step 4 Starter Pack ceremony state
  const [starterPack, setStarterPack] = useState<StarterPackPayload | null>(null);
  const [generatingPack, setGeneratingPack] = useState(false);
  const [packError, setPackError] = useState<string | null>(null);
  const [finishing, setFinishing] = useState(false);

  useEffect(() => {
    if (!state) return;
    if (state.workspace.industry_key) {
      setIndustryKey(state.workspace.industry_key);
    }
    if (state.workspace.target_role) setTargetRole(state.workspace.target_role);
    if (state.workspace.target_level) {
      const lvl = state.workspace.target_level;
      const mapped =
        lvl === 'P5'
          ? 'junior_1_3'
          : lvl === 'P6'
            ? 'senior_3_5'
            : lvl === 'P7'
              ? 'staff_5_plus'
              : lvl === 'P8'
                ? 'lead_mgmt'
                : lvl;
      setTargetLevel(mapped);
    }
    if (state.onboarding.custom_level_label) setCustomLevelLabel(state.onboarding.custom_level_label);
    if (state.onboarding.jd_excerpt) {
      setJdExcerpt(state.onboarding.jd_excerpt);
      setShowJdBox(true);
    }
    if (state.onboarding.focus_domains.length > 0) {
      setFocusDomains(state.onboarding.focus_domains);
    }
    const matched = presets.find((p) => p.id === state.llm.preset_id) ?? presets[0];
    if (matched) {
      setSelectedPreset(matched.id);
      setBaseUrl(state.llm.base_url || matched.base_url);
      setModelName(state.llm.model || matched.default_model);
    }
  }, [state]); // eslint-disable-line react-hooks/exhaustive-deps

  const activeIndustry = industries.find((ind) => ind.key === industryKey) ?? industries[0];

  function handleSelectIndustry(ind: IndustryCategoryItem) {
    setIndustryKey(ind.key);
    const defaultRole = english ? ind.role_suggestions[0]?.en : ind.role_suggestions[0]?.zh;
    if (defaultRole) setTargetRole(defaultRole);
    const defaultDirs = ind.focus_directions
      .slice(0, 3)
      .map((d) => (english ? d.en : d.zh));
    setFocusDomains(defaultDirs);
  }

  function toggleDomain(label: string) {
    setFocusDomains((prev) =>
      prev.includes(label) ? prev.filter((item) => item !== label) : [...prev, label].slice(0, 8),
    );
  }

  function handleAddCustomDirection() {
    const val = customDirectionInput.trim();
    if (!val) return;
    if (!focusDomains.includes(val) && focusDomains.length < 8) {
      setFocusDomains((prev) => [...prev, val]);
    }
    setCustomDirectionInput('');
  }

  function handlePresetSelect(preset: LlmPresetItem) {
    setSelectedPreset(preset.id);
    if (!preset.custom) {
      setBaseUrl(preset.base_url);
      setModelName(preset.default_model);
    }
    setTestResult(null);
  }

  async function handleStep2Next() {
    setSavingStep2(true);
    try {
      const fallbackRole = english
        ? activeIndustry.role_suggestions[0]?.en || 'Target Role'
        : activeIndustry.role_suggestions[0]?.zh || '目标岗位';
      const effectiveDomains =
        focusDomains.length > 0
          ? focusDomains
          : activeIndustry.focus_directions.slice(0, 3).map((d) => (english ? d.en : d.zh));
      await saveProfile({
        industry_key: industryKey,
        target_role: targetRole.trim() || fallbackRole,
        target_level: targetLevel || 'senior_3_5',
        custom_level_label: customLevelLabel.trim() || null,
        jd_excerpt: jdExcerpt.trim() || null,
        focus_domains: effectiveDomains,
      });
      setStep(3);
    } finally {
      setSavingStep2(false);
    }
  }

  async function handleTestAndSaveByok() {
    const activePreset = presets.find((p) => p.id === selectedPreset) ?? presets[0];
    if (!apiKey.trim()) {
      setTestResult({ ok: false, message: text('请先粘贴 API Key。', 'Please paste an API key first.') });
      return;
    }
    setTesting(true);
    setTestResult(null);
    try {
      const res = await authApi.testWorkspaceLlm({
        provider: activePreset?.provider || 'openai',
        base_url: baseUrl.trim() || activePreset?.base_url || '',
        model: modelName.trim() || activePreset?.default_model || '',
        api_key: apiKey.trim(),
        save_on_success: true,
      });
      if (res.ok) {
        setApiKey('');
        setTestResult({
          ok: true,
          latencyMs: res.latency_ms,
          message: text(
            `连通验证成功 · ${res.model || modelName} · 首响延迟 ${res.latency_ms} ms · 已加密保存至当前工作区`,
            `Connected · ${res.model || modelName} · ${res.latency_ms} ms · Encrypted & saved`,
          ),
        });
        await refresh();
      } else {
        setTestResult({ ok: false, message: res.error || text('连接测试失败，请检查密钥与地址。', 'Connection test failed.') });
      }
    } catch (err) {
      setTestResult({
        ok: false,
        message: err instanceof Error ? err.message : text('测通请求失败，请检查网络。', 'Connection check failed.'),
      });
    } finally {
      setTesting(false);
    }
  }

  const llmConfigured = Boolean(state?.llm.configured || (state?.llm as { ready?: boolean } | undefined)?.ready);

  async function triggerStarterPackGeneration(force = false) {
    setGeneratingPack(true);
    setPackError(null);
    try {
      const res = await authApi.generateStarterPack({ count: 6, force });
      setStarterPack(res);
    } catch (err) {
      setPackError(
        err instanceof Error
          ? err.message
          : text('生成母题包时遇到问题，可重试或直接进入工作台。', 'Starter pack generation failed; retry or enter workspace.'),
      );
    } finally {
      setGeneratingPack(false);
    }
  }

  useEffect(() => {
    if (step !== 4) return;
    if (starterPack || generatingPack) return;
    if (llmConfigured) {
      void triggerStarterPackGeneration(false);
    } else {
      setStarterPack({
        status: 'llm_unconfigured',
        generated_count: 0,
        items: [],
      });
    }
  }, [step, llmConfigured]); // eslint-disable-line react-hooks/exhaustive-deps

  async function handleFinish(destination?: string) {
    setFinishing(true);
    try {
      await completeWizard();
      if (destination) {
        navigate(destination, { replace: true });
      }
    } finally {
      setFinishing(false);
    }
  }

  const llmSourceLabel =
    state?.llm.source === 'shared'
      ? text(
          `来源：实例共享默认模型（${state.llm.model || state.llm.provider}）· 账号每日共享额度 ¥${state.llm.daily_limit_cny || '10.00'}`,
          `Source: Shared default (${state.llm.model || state.llm.provider}) · Account daily budget ¥${state.llm.daily_limit_cny || '10.00'}`,
        )
      : state?.llm.source === 'byok'
        ? text(
            `来源：工作区专属 BYOK（${state.llm.model || state.llm.provider}）· Fernet 路径加密`,
            `Source: Workspace BYOK (${state.llm.model || state.llm.provider}) · Fernet encrypted`,
          )
        : text(
            `来源：已有全局模型配置（${state?.llm.model || state?.llm.provider || 'ready'}）`,
            `Source: Existing owner model (${state?.llm.model || state?.llm.provider || 'ready'})`,
          );

  const candidateDirections = activeIndustry.focus_directions.map((d) =>
    english ? d.en : d.zh,
  );
  const customOnlyDirections = focusDomains.filter((d) => !candidateDirections.includes(d));

  return (
    <div className="cp-ob-page" data-testid="cp-onboarding-wizard">
      <header className="cp-ob-topbar">
        <div className="cp-ob-brand">
          <BrandEmblem size={30} />
          <span>InterviewBuddy</span>
        </div>

        <nav className="cp-ob-stepper" aria-label={text('新手向导步骤', 'Onboarding steps')}>
          {[
            { n: 1 as const, zh: '认识闭环', en: 'Honest Loop' },
            { n: 2 as const, zh: '行业与方向', en: 'Industry & Role' },
            { n: 3 as const, zh: '模型就绪', en: 'Model Setup' },
            { n: 4 as const, zh: '专属母题包', en: 'Starter Pack' },
          ].map((item) => (
            <button
              key={item.n}
              type="button"
              className={`cp-ob-step-pill${step === item.n ? ' is-active' : step > item.n ? ' is-done' : ''}`}
              onClick={() => {
                if (item.n < step) setStep(item.n);
              }}
            >
              <span className="cp-ob-step-num">{step > item.n ? '✓' : item.n}</span>
              <span>{text(item.zh, item.en)}</span>
            </button>
          ))}
        </nav>

        <button type="button" className="cp-ob-skip-btn" onClick={() => void skipWizard()}>
          {text('跳过向导 →', 'Skip wizard →')}
        </button>
      </header>

      <main className="cp-ob-main">
        {step === 1 && (
          <>
            <span className="cp-ob-step-tag">
              {text('全行业实证向导 · Step 1 / 4', 'All-Industry Setup · Step 1 / 4')}
            </span>
            <div className="cp-ob-hero">
              <h1>
                {text(
                  '欢迎来到 InterviewBuddy，全行业面试实证进阶工作台',
                  'Welcome to InterviewBuddy — Evidence-Driven Interview Mastery Across Industries',
                )}
              </h1>
              <p>
                {text(
                  '无论你备战技术研发、产品运营、金融咨询、公考教招还是医药职能，每一分能力坐标都建立在真实作答证据之上。',
                  'Whether preparing for Tech, Product, Consulting, Civil Service, or Healthcare — every competency score is backed by verifiable answer evidence.',
                )}
              </p>
            </div>

            <div className="cp-ob-pillars">
              <article className="cp-ob-pillar-card">
                <div className="cp-ob-pillar-top">
                  <span className="cp-ob-pillar-num">01</span>
                  <span className="cp-auth-loop-tag is-score">{text('独立评分', 'Rubric Evidence')}</span>
                </div>
                <h2>{text('真实作答诊断', 'Real-Answer Diagnosis')}</h2>
                <p>
                  {text(
                    '支持单选、多选、填空、情境排错、自由问答、案例推演方案与代码设计 7 大实战题型，逐项 Rubric 定位差距。',
                    '7 adaptive question formats including structured Case & Proposal writing and Code design with strict rubric scoring.',
                  )}
                </p>
              </article>

              <article className="cp-ob-pillar-card">
                <div className="cp-ob-pillar-top">
                  <span className="cp-ob-pillar-num">02</span>
                  <span className="cp-auth-loop-tag is-partial">{text('靶向深学', 'Visual Study')}</span>
                </div>
                <h2>{text('按失分项精学', 'Targeted Gap Study')}</h2>
                <p>
                  {text(
                    '针对失分条目召唤结构化拆解图、推演沙盘、对比矩阵与多轮苏格拉底追问，把核心方法论真正吃透。',
                    'Turn every missed criterion into interactive visual frameworks, comparison matrices, and Socratic coaching.',
                  )}
                </p>
              </article>

              <article className="cp-ob-pillar-card">
                <div className="cp-ob-pillar-top">
                  <span className="cp-ob-pillar-num">03</span>
                  <span className="cp-auth-loop-tag is-pass">{text('同域新题验证', 'Fresh Retest')}</span>
                </div>
                <h2>{text('同域新题复测', 'Fresh Domain Retest')}</h2>
                <p>
                  {text(
                    '学完自动安排同能力维度独立新题复测，交叉核验原失分项通过后才点亮本工作区能力雷达。',
                    'Verify mastery with unseen questions in the same competency domain before updating your radar.',
                  )}
                </p>
              </article>
            </div>

            <div className="cp-ob-honest-strip">
              <EvidenceGauge domains={HONEST_PREVIEW} size={104} subtitle="" unknownLabel="" />
              <div className="cp-ob-honest-copy">
                <div className="cp-ob-honest-title">
                  <span>
                    {text(
                      '诚实边界原则：零内置灌水题库，证据不足永远显示 UNKNOWN（绝不折算为 0 分）',
                      'Honesty First: Zero canned filler banks; unassessed domains stay UNKNOWN — never 0',
                    )}
                  </span>
                  <span className="cp-auth-unknown-pill">• UNKNOWN</span>
                </div>
                <p>
                  {text(
                    '每个求职工作区拥有完全独立的题库、经历材料与能力树，切换行业或新建目标岗位互不干扰。',
                    'Each job workspace maintains strictly isolated questions, resume/case materials, and competency trees.',
                  )}
                </p>
              </div>
            </div>
          </>
        )}

        {step === 2 && (
          <section className="cp-ob-card" aria-label={text('选择行业、目标岗位与学习方向', 'Select industry, target role & learning directions')}>
            <div className="cp-ob-card-head">
              <h2>{text('选择所属行业赛道、目标岗位与学习内容方向', 'Select your industry, target role & study directions')}</h2>
              <p>
                {text(
                  '系统不混入任何无关行业的内置题库；AI 将完全依据你在此选定的行业、岗位与学习方向生成专属能力树和母题包。',
                  'No generic static question packs are mixed in. Your competency radar and starter pack are tailored strictly to your selection.',
                )}
              </p>
            </div>

            <div className="cp-ob-section">
              <span className="cp-ob-section-label">{text('1. 选择行业赛道（8 大全行业覆盖）', '1. Choose industry vertical (8 sectors)')}</span>
              <div className="cp-ob-industry-grid" role="radiogroup" aria-label={text('行业赛道', 'Industry sector')}>
                {industries.map((ind) => {
                  const active = ind.key === industryKey;
                  return (
                    <button
                      key={ind.key}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      data-testid={`cp-industry-${ind.key}`}
                      className={`cp-ob-industry-card${active ? ' is-active' : ''}`}
                      onClick={() => handleSelectIndustry(ind)}
                    >
                      <div className="cp-ob-industry-top">
                        <strong>{english ? ind.en_name : ind.zh_name}</strong>
                        <span className="cp-ob-industry-fmt">
                          {ind.default_practical_format === 'code'
                            ? text('代码实战', 'Code')
                            : text('案例推演', 'Case')}
                        </span>
                      </div>
                      <small>{english ? ind.en_desc : ind.zh_desc}</small>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="cp-ob-section">
              <span className="cp-ob-section-label">{text('2. 目标岗位与可选 JD 摘要', '2. Target role & optional JD excerpt')}</span>
              <div className="cp-ob-chip-row">
                {activeIndustry.role_suggestions.map((preset) => {
                  const val = text(preset.zh, preset.en);
                  const active = targetRole.trim() === preset.zh || targetRole.trim() === preset.en;
                  return (
                    <button
                      key={preset.en}
                      type="button"
                      className={`cp-ob-chip${active ? ' is-active' : ''}`}
                      onClick={() => setTargetRole(val)}
                    >
                      {val}
                    </button>
                  );
                })}
              </div>
              <input
                type="text"
                aria-label={text('自定义目标岗位', 'Custom target role')}
                className="cp-auth-input"
                value={targetRole}
                onChange={(e) => setTargetRole(e.target.value)}
                placeholder={text('输入具体目标岗位，如：管理咨询顾问 / 商业化产品经理 / 选调生', 'e.g. Management Consultant / SaaS PM')}
              />
              <button
                type="button"
                className="cp-auth-link-btn"
                style={{ alignSelf: 'flex-start' }}
                onClick={() => setShowJdBox((v) => !v)}
              >
                {showJdBox
                  ? text('收起岗位 JD 摘要 ▴', 'Hide JD excerpt ▴')
                  : text('+ 粘贴目标岗位 JD 核心要求（可选，让母题生成更贴合）▾', '+ Paste target JD requirements (optional) ▾')}
              </button>
              {showJdBox && (
                <textarea
                  rows={3}
                  maxLength={4000}
                  className="cp-auth-input"
                  aria-label={text('目标岗位 JD 摘要', 'Target JD excerpt')}
                  value={jdExcerpt}
                  onChange={(e) => setJdExcerpt(e.target.value)}
                  placeholder={text('粘贴目标岗位职责与任职要求摘要…', 'Paste key responsibilities and qualifications…')}
                />
              )}
            </div>

            <div className="cp-ob-section">
              <span className="cp-ob-section-label">{text('3. 通用资历阶段与职级刻度', '3. Seniority stage')}</span>
              <div className="cp-ob-level-seg" role="radiogroup" aria-label={text('目标资历阶段', 'Seniority stage')}>
                {seniorityLevels.map((lvl) => (
                  <button
                    key={lvl.id}
                    type="button"
                    role="radio"
                    aria-checked={targetLevel === lvl.id}
                    className={targetLevel === lvl.id ? 'is-active' : ''}
                    onClick={() => setTargetLevel(lvl.id)}
                  >
                    {text(lvl.zh, lvl.en)}
                  </button>
                ))}
              </div>
              <input
                type="text"
                maxLength={48}
                aria-label={text('可选内部职级标签', 'Optional custom level label')}
                className="cp-auth-input"
                value={customLevelLabel}
                onChange={(e) => setCustomLevelLabel(e.target.value)}
                placeholder={text('可选：补充企业/体系职级名（如 P6 / VP / Senior Associate / 主任科员）', 'Optional custom level badge (e.g. L5 / VP / Associate)')}
              />
            </div>

            <div className="cp-ob-section">
              <span className="cp-ob-section-label">
                {text('4. 要重点学习与考核的内容方向（多选或自定义，将直接生成工作区能力树与母题）', '4. Learning & assessment directions (multi-select or add custom)')}
              </span>
              <div className="cp-ob-domain-grid">
                {candidateDirections.map((label) => {
                  const selected = focusDomains.includes(label);
                  return (
                    <button
                      key={label}
                      type="button"
                      className={`cp-ob-domain-card${selected ? ' is-selected' : ''}`}
                      aria-pressed={selected}
                      onClick={() => toggleDomain(label)}
                    >
                      <span className="cp-ob-domain-check" aria-hidden="true">
                        {selected ? <Icon name="check" size={11} /> : null}
                      </span>
                      <span>{label}</span>
                    </button>
                  );
                })}
                {customOnlyDirections.map((label) => (
                  <button
                    key={label}
                    type="button"
                    className="cp-ob-domain-card is-selected"
                    aria-pressed={true}
                    onClick={() => toggleDomain(label)}
                  >
                    <span className="cp-ob-domain-check" aria-hidden="true">
                      <Icon name="check" size={11} />
                    </span>
                    <span>{label}</span>
                  </button>
                ))}
              </div>
              <div className="cp-ob-custom-dir-row">
                <input
                  type="text"
                  maxLength={60}
                  className="cp-auth-input"
                  aria-label={text('添加自定义学习方向', 'Add custom study direction')}
                  value={customDirectionInput}
                  onChange={(e) => setCustomDirectionInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      handleAddCustomDirection();
                    }
                  }}
                  placeholder={text('输入细分学习专题（如：SaaS 定价模型 / 申论大作文 / 供应链 S&OP）回车添加', 'Type a custom topic and press Enter')}
                />
                <button
                  type="button"
                  className="cp-auth-secondary-btn"
                  onClick={handleAddCustomDirection}
                >
                  {text('+ 添加方向', '+ Add topic')}
                </button>
              </div>
            </div>
          </section>
        )}

        {step === 3 && (
          <section className="cp-ob-card" aria-label={text('AI 模型就绪配置', 'AI model readiness')}>
            <div className="cp-ob-card-head">
              <h2>
                {llmConfigured
                  ? text('AI 模型已就绪，下一步为你实时生成专属母题包', 'AI model ready — next we generate your tailored starter pack')
                  : text('连接你的 AI 模型密钥，开启专属母题生成与实时面试官', 'Connect your AI model key to unlock live starter pack generation')}
              </h2>
              <p>
                {text(
                  '密钥采用工作区绑定 Fernet 加密存储，绝不明文回显，也不会向任何其他账号或工作区共享。',
                  'Keys are sealed with workspace-bound Fernet encryption, never echoed in plaintext, and strictly isolated.',
                )}
              </p>
            </div>

            {llmConfigured && (
              <div className="cp-ob-ready-banner" role="status">
                <span className="cp-ob-ready-icon">
                  <Icon name="shield-check" size={14} />
                </span>
                <div className="cp-ob-ready-copy">
                  <strong>
                    {text(
                      'AI 模型已接通 · 支持按所选行业与岗位实时定制专属母题包、模拟追问与逐项判分',
                      'Model connected · Ready for tailored starter pack generation, live exams & coaching',
                    )}
                  </strong>
                  <span>{llmSourceLabel}</span>
                </div>
              </div>
            )}

            {llmConfigured && !showOverrideForm ? (
              <button
                type="button"
                className="cp-auth-secondary-btn"
                onClick={() => setShowOverrideForm(true)}
              >
                {text('想改用当前工作区独立 API Key (BYOK)？展开配置 ▾', 'Prefer a dedicated workspace API key (BYOK)? Configure ▾')}
              </button>
            ) : (
              <div className="cp-ob-section">
                <span className="cp-ob-section-label">{text('选择模型服务商预设', 'Select provider preset')}</span>
                <div className="cp-ob-chip-row">
                  {presets.map((p) => {
                    const displayLabel = english
                      ? p.name_en || p.name || p.label || p.id
                      : p.name || p.label || p.id;
                    return (
                      <button
                        key={p.id}
                        type="button"
                        className={`cp-ob-chip${selectedPreset === p.id ? ' is-active' : ''}`}
                        onClick={() => handlePresetSelect(p)}
                      >
                        {displayLabel}
                      </button>
                    );
                  })}
                </div>

                <div className="cp-ob-key-row">
                  <input
                    type="password"
                    aria-label="API Key"
                    className="cp-auth-input is-mono"
                    style={{ flex: 1 }}
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                    placeholder={
                      presets.find((p) => p.id === selectedPreset)?.key_placeholder ||
                      'sk-••••••••••••••••••••••••'
                    }
                  />
                  <button
                    type="button"
                    className="cp-auth-secondary-btn"
                    disabled={testing}
                    onClick={() => void handleTestAndSaveByok()}
                  >
                    <Icon name="sparkles" size={14} />
                    <span>{testing ? text('测通中…', 'Testing…') : text('一键测通并保存', 'Test & save')}</span>
                  </button>
                </div>

                <button
                  type="button"
                  className="cp-auth-link-btn"
                  style={{ alignSelf: 'flex-start' }}
                  onClick={() => setShowAdvanced((v) => !v)}
                >
                  {showAdvanced
                    ? text('收起 Base URL 与模型名 ▴', 'Hide Base URL & model ▴')
                    : text('展开自定义 Base URL / 模型名 ▾', 'Customize Base URL / model ▾')}
                </button>

                {showAdvanced && (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
                    <input
                      type="url"
                      className="cp-auth-input is-mono"
                      aria-label="Base URL"
                      value={baseUrl}
                      onChange={(e) => setBaseUrl(e.target.value)}
                      placeholder="https://api.deepseek.com/v1"
                    />
                    <input
                      type="text"
                      className="cp-auth-input is-mono"
                      aria-label={text('模型名称', 'Model name')}
                      value={modelName}
                      onChange={(e) => setModelName(e.target.value)}
                      placeholder="deepseek-chat"
                    />
                  </div>
                )}

                {testResult && (
                  <div
                    role={testResult.ok ? 'status' : 'alert'}
                    className={testResult.ok ? 'cp-ob-prefill-banner' : 'cp-auth-alert'}
                  >
                    <span>{testResult.message}</span>
                  </div>
                )}
              </div>
            )}
          </section>
        )}

        {step === 4 && (
          <section className="cp-ob-card" data-testid="cp-starter-pack-step" aria-label={text('AI 实时生成专属母题包', 'Tailored AI starter pack')}>
            <div className="cp-ob-card-head">
              <div className="cp-ob-pack-summary-pills">
                <span className="cp-ob-step-tag">
                  {english ? activeIndustry.en_name : activeIndustry.zh_name}
                </span>
                <span className="cp-auth-unknown-pill">{targetRole}</span>
              </div>
              <h2>
                {generatingPack
                  ? text('正在按你的岗位与学习方向实时锻造专属母题包…', 'Generating your role-tailored starter question pack…')
                  : starterPack?.status === 'ready'
                    ? text(`已为你生成 ${starterPack.generated_count} 道岗位专属母题`, `${starterPack.generated_count} tailored starter questions ready`)
                    : text('准备生成岗位专属母题包', 'Tailored Starter Question Pack')}
              </h2>
              <p>
                {text(
                  '所有母题均经严格结构化 Schema 与逐项评分标准校验，仅保存在你当前的私有工作区题库中。',
                  'Every question is validated against strict rubric schemas and saved exclusively in your private workspace.',
                )}
              </p>
            </div>

            {generatingPack && (
              <div className="cp-ob-pack-loading" role="status">
                <Icon name="sparkles" size={18} />
                <span>
                  {text(
                    `正在围绕「${focusDomains.slice(0, 3).join(' · ')}」编排多题型诊断母题与逐项 Rubric…`,
                    `Authoring multi-format questions & rubrics for "${focusDomains.slice(0, 3).join(' · ')}"…`,
                  )}
                </span>
              </div>
            )}

            {packError && (
              <div className="cp-auth-alert" role="alert">
                <span>{packError}</span>
                <button
                  type="button"
                  className="cp-auth-secondary-btn"
                  onClick={() => void triggerStarterPackGeneration(true)}
                >
                  {text('重新生成', 'Retry generation')}
                </button>
              </div>
            )}

            {!generatingPack && starterPack?.status === 'llm_unconfigured' && (
              <div className="cp-ob-prefill-banner" role="status">
                <Icon name="sparkles" size={15} />
                <span>
                  {starterPack.message ||
                    text(
                      '当前工作区暂未配置可用模型，因此保持纯净空题库（不塞入无关静态题）。进入工作台连接模型后，可在资料库一键生成专属母题包。',
                      'No LLM is configured yet, so your workspace stays clean with zero unrelated static questions. Connect a model anytime in Settings to generate your starter pack.',
                    )}
                </span>
              </div>
            )}

            {!generatingPack && starterPack?.items && starterPack.items.length > 0 && (
              <div className="cp-ob-pack-list" data-testid="cp-starter-pack-items">
                {starterPack.items.map((item, idx) => {
                  const badge = FORMAT_BADGE_LABELS[item.format] ?? { zh: item.format, en: item.format };
                  return (
                    <article key={item.id || idx} className="cp-ob-pack-item">
                      <div className="cp-ob-pack-item-meta">
                        <span className="cp-ob-pack-fmt">{text(badge.zh, badge.en)}</span>
                        {item.skill_name && <span className="cp-ob-pack-skill">{item.skill_name}</span>}
                        <span className="cp-ob-pack-diff">L{item.difficulty}</span>
                      </div>
                      <p className="cp-ob-pack-title">{item.title}</p>
                    </article>
                  );
                })}
              </div>
            )}

            {!generatingPack && llmConfigured && (
              <div className="cp-ob-pack-actions">
                <button
                  type="button"
                  className="cp-auth-secondary-btn"
                  onClick={() => void triggerStarterPackGeneration(true)}
                >
                  <Icon name="sparkles" size={14} />
                  <span>{text('按当前方向再生成一批', 'Generate another batch')}</span>
                </button>
                {starterPack?.items && starterPack.items.length > 0 && (
                  <button
                    type="button"
                    className="cp-auth-secondary-btn"
                    onClick={() => void handleFinish('/chat/exam')}
                  >
                    <Icon name="target" size={14} />
                    <span>{text('立即前往考场实战 →', 'Start a practice exam now →')}</span>
                  </button>
                )}
              </div>
            )}
          </section>
        )}
      </main>

      <footer className={`cp-ob-footer${step > 1 ? ' is-narrow' : ''}`}>
        {step === 1 ? (
          <span className="cp-ob-footer-hint">
            {text('全程可跳过，随时可在 ⌘K 或设置页切换行业、重跑向导与生成新方向母题', 'Skippable anytime · Switch industries or regenerate starter packs anytime')}
          </span>
        ) : (
          <button
            type="button"
            className="cp-auth-secondary-btn"
            onClick={() => setStep((s) => (s === 4 ? 3 : s === 3 ? 2 : 1))}
          >
            {text('← 上一步', '← Back')}
          </button>
        )}

        <div className="cp-ob-footer-actions">
          {step === 1 && (
            <button type="button" className="cp-ob-cta-btn" onClick={() => setStep(2)}>
              {text('下一步：选择行业、岗位与学习方向 →', 'Next: Industry, role & focus →')}
            </button>
          )}
          {step === 2 && (
            <button
              type="button"
              className="cp-ob-cta-btn"
              disabled={savingStep2}
              onClick={() => void handleStep2Next()}
            >
              {savingStep2 ? text('正在保存能力树…', 'Saving profile…') : text('保存并检查 AI 模型就绪 →', 'Save & check AI model →')}
            </button>
          )}
          {step === 3 && (
            <>
              <button
                type="button"
                className="cp-auth-secondary-btn"
                disabled={finishing}
                onClick={() => void handleFinish()}
              >
                {text('跳过生成，直接进工作台', 'Skip pack & enter workspace')}
              </button>
              <button type="button" className="cp-ob-cta-btn" onClick={() => setStep(4)}>
                {text('下一步：AI 生成专属母题包 →', 'Next: Generate AI starter pack →')}
              </button>
            </>
          )}
          {step === 4 && (
            <button
              type="button"
              className="cp-ob-cta-btn"
              disabled={finishing || generatingPack}
              onClick={() => void handleFinish()}
            >
              {finishing
                ? text('正在进入工作台…', 'Entering workspace…')
                : text('完成向导，开启工作台导览 →', 'Finish & enter workspace →')}
            </button>
          )}
        </div>
      </footer>
    </div>
  );
}
