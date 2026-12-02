import { useEffect, useState } from 'react';
import { authApi, type LlmPresetItem } from '../../api/auth';
import { useLocale } from '../../i18n';
import { BrandEmblem } from '../kit/BrandEmblem';
import { EvidenceGauge, type GaugeDomain } from '../kit/EvidenceGauge';
import { Icon } from '../kit/Icon';
import { ShieldCheckIcon } from '../auth/OAuthIcons';
import { useOnboarding } from './OnboardingContext';

const HONEST_PREVIEW: ReadonlyArray<GaugeDomain> = [
  { key: 'rag', name: 'RAG', current: 4.1, target: 4.0, status: 'PASS' },
  { key: 'agent', name: 'Agent', current: 4.0, target: 4.0, status: 'PASS' },
  { key: 'ctx', name: 'Context', current: 3.0, target: 4.0, status: 'PARTIAL' },
  { key: 'sys', name: 'System', current: 2.4, target: 4.0, status: 'GAP' },
  { key: 'eval', name: 'Eval', current: null, target: 4.0, status: 'UNKNOWN' },
  { key: 'infer', name: 'Infer', current: null, target: 4.0, status: 'UNKNOWN' },
];

const ROLE_PRESETS = [
  { zh: 'AI Agent 应用开发工程师', en: 'AI Agent Engineer' },
  { zh: 'LLM 应用研发工程师', en: 'LLM Application Engineer' },
  { zh: 'RAG / 检索架构师', en: 'RAG & Retrieval Architect' },
  { zh: '大模型推理与部署工程师', en: 'LLM Inference & Serving Engineer' },
  { zh: '全栈 AI 工程师', en: 'Full-Stack AI Engineer' },
];

const LEVELS = [
  { id: 'P5', zh: 'P5 · 中级工程师', en: 'P5 · Mid-level' },
  { id: 'P6', zh: 'P6 · 高级工程师', en: 'P6 · Senior' },
  { id: 'P7', zh: 'P7 · 资深/专家', en: 'P7 · Staff' },
  { id: 'P8', zh: 'P8 · 架构师', en: 'P8 · Principal' },
];

const FOCUS_DOMAINS = [
  { code: 'rag', zh: 'RAG 检索增强架构', en: 'RAG & Retrieval' },
  { code: 'harness', zh: 'Agent 编排与状态机', en: 'Agent Orchestration' },
  { code: 'ctx', zh: '上下文与记忆工程', en: 'Context & Memory' },
  { code: 'infer', zh: '模型推理与 vLLM 部署', en: 'Inference & Serving' },
  { code: 'eval', zh: '评估体系与可观测', en: 'Evaluation & Observability' },
  { code: 'sys', zh: '高可用系统与多租户', en: 'High-Availability Systems' },
];

const FALLBACK_PRESETS: LlmPresetItem[] = [
  { id: 'deepseek', label: 'DeepSeek', provider: 'deepseek', base_url: 'https://api.deepseek.com/v1', default_model: 'deepseek-chat', models: [] },
  { id: 'openai', label: 'OpenAI', provider: 'openai', base_url: 'https://api.openai.com/v1', default_model: 'gpt-4o-mini', models: [] },
  { id: 'anthropic', label: 'Anthropic', provider: 'anthropic', base_url: 'https://api.anthropic.com/v1', default_model: 'claude-3-5-sonnet-latest', models: [] },
  { id: 'gemini', label: 'Gemini', provider: 'gemini', base_url: 'https://generativelanguage.googleapis.com/v1beta/openai', default_model: 'gemini-2.5-flash', models: [] },
  { id: 'custom', label: 'OpenAI 兼容', provider: 'openai', base_url: '', default_model: '', models: [], custom: true },
];

export default function OnboardingWizard() {
  const english = useLocale() === 'en';
  const text = (zh: string, en: string) => (english ? en : zh);
  const { state, refresh, saveProfile, completeWizard, skipWizard } = useOnboarding();

  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [targetRole, setTargetRole] = useState('AI Agent 应用开发工程师');
  const [targetLevel, setTargetLevel] = useState('P6');
  const [focusDomains, setFocusDomains] = useState<string[]>(['rag', 'harness', 'ctx']);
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
  const [finishing, setFinishing] = useState(false);

  useEffect(() => {
    if (!state) return;
    if (state.workspace.target_role) setTargetRole(state.workspace.target_role);
    if (state.workspace.target_level) setTargetLevel(state.workspace.target_level);
    if (state.onboarding.focus_domains.length > 0) setFocusDomains(state.onboarding.focus_domains);
    const matched = presets.find((p) => p.id === state.llm.preset_id) ?? presets[0];
    if (matched) {
      setSelectedPreset(matched.id);
      setBaseUrl(state.llm.base_url || matched.base_url);
      setModelName(state.llm.model || matched.default_model);
    }
  }, [state]); // eslint-disable-line react-hooks/exhaustive-deps

  function toggleDomain(code: string) {
    setFocusDomains((prev) =>
      prev.includes(code) ? prev.filter((item) => item !== code) : [...prev, code],
    );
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
      await saveProfile({
        target_role: targetRole.trim() || 'AI Agent 应用开发工程师',
        target_level: targetLevel || 'P6',
        focus_domains: focusDomains,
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

  async function handleFinish() {
    setFinishing(true);
    try {
      await completeWizard();
    } finally {
      setFinishing(false);
    }
  }

  const llmConfigured = Boolean(state?.llm.configured);
  const llmSourceLabel =
    state?.llm.source === 'shared'
      ? text(
          `来源：实例共享默认模型（${state.llm.model || state.llm.provider}）· 当前工作区今日额度 ¥${state.llm.daily_limit_cny || '10.00'}`,
          `Source: Shared default (${state.llm.model || state.llm.provider}) · Daily workspace budget ¥${state.llm.daily_limit_cny || '10.00'}`,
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

  return (
    <div className="cp-ob-page" data-testid="cp-onboarding-wizard">
      <header className="cp-ob-topbar">
        <div className="cp-ob-brand">
          <BrandEmblem size={30} />
          <span>CareerPilot</span>
        </div>

        <nav className="cp-ob-stepper" aria-label={text('新手向导步骤', 'Onboarding steps')}>
          {[
            { n: 1 as const, zh: '认识闭环', en: 'Honest Loop' },
            { n: 2 as const, zh: '岗位校准', en: 'Target Role' },
            { n: 3 as const, zh: '模型就绪', en: 'Model Setup' },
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
              {text('60 秒就绪向导 · Step 1 / 3', '60-Second Setup · Step 1 / 3')}
            </span>
            <div className="cp-ob-hero">
              <h1>{text('欢迎来到 CareerPilot，用证据驱动每一次面试进阶', 'Welcome to CareerPilot — Evidence-Driven Mastery')}</h1>
              <p>
                {text(
                  '我们不做廉价的“刷题打分”，而是陪你走通一条可追溯的实证学习闭环。',
                  'No vanity scores. Follow a traceable loop from real answers to targeted study and unseen retests.',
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
                    '支持 6 种工程题型与 AI 实时组卷，逐条 Rubric 定位你的真实表达盲区与逻辑缺口。',
                    '6 engineering question formats with live exam generation and strict rubric gap localization.',
                  )}
                </p>
              </article>

              <article className="cp-ob-pillar-card">
                <div className="cp-ob-pillar-top">
                  <span className="cp-ob-pillar-num">02</span>
                  <span className="cp-auth-loop-tag is-partial">{text('11 类视觉工具', '11 Visual Tools')}</span>
                </div>
                <h2>{text('按失分项精学', 'Targeted Gap Study')}</h2>
                <p>
                  {text(
                    '针对本次失分点召唤架构图、单步推演器、参数实验舱与数学公式拆解，把原理讲透。',
                    'Summon architecture diagrams, step-by-step trace steppers, parameter labs & KaTeX math breakdowns.',
                  )}
                </p>
              </article>

              <article className="cp-ob-pillar-card">
                <div className="cp-ob-pillar-top">
                  <span className="cp-ob-pillar-num">03</span>
                  <span className="cp-auth-loop-tag is-pass">{text('同域独立覆盖', 'Fresh Coverage')}</span>
                </div>
                <h2>{text('同域新题复测', 'Fresh Domain Retest')}</h2>
                <p>
                  {text(
                    '学完自动安排同能力域独立新题复测，交叉核验原失分项是否真正掌握并更新画像。',
                    'Verify improvement with independent unseen questions before updating your competency radar.',
                  )}
                </p>
              </article>
            </div>

            <div className="cp-ob-honest-strip">
              <EvidenceGauge domains={HONEST_PREVIEW} size={104} subtitle="" unknownLabel="" />
              <div className="cp-ob-honest-copy">
                <div className="cp-ob-honest-title">
                  <span>{text('诚实边界原则：证据不足永远显示 UNKNOWN，绝不伪造 0 分', 'Honesty First: Unassessed domains stay UNKNOWN — never 0')}</span>
                  <span className="cp-auth-unknown-pill">• UNKNOWN</span>
                </div>
                <p>
                  {text(
                    '所有记忆与评估明确区分 4 类溯源徽章（仓库观察 / 用户自述 / 独立评分 / AI 草稿），让你清楚每一分从何而来。',
                    'Every memory and score carries explicit provenance badges (Repository Observation / User Statement / Independent Score / AI Draft).',
                  )}
                </p>
              </div>
            </div>
          </>
        )}

        {step === 2 && (
          <section className="cp-ob-card" aria-label={text('校准目标岗位与方向', 'Target role calibration')}>
            <div className="cp-ob-card-head">
              <h2>{text('校准你的目标岗位与重点攻克方向', 'Calibrate your target role & focus domains')}</h2>
              <p>
                {text(
                  '这将直接决定 AI 面试官的出题深度、能力雷达基准线与每日聚焦建议。',
                  'Guides question difficulty, competency radar baselines, and daily focus priorities.',
                )}
              </p>
            </div>

            {state?.workspace.has_existing_profile && (
              <div className="cp-ob-prefill-banner" role="status">
                <Icon name="check" size={14} />
                <span>
                  {text(
                    `已识别工作区「${state.workspace.slug}」现有设定并自动预填，可直接确认或调整`,
                    `Pre-filled from existing "${state.workspace.slug}" workspace settings — confirm or adjust anytime`,
                  )}
                </span>
              </div>
            )}

            <div className="cp-ob-section">
              <span className="cp-ob-section-label">{text('目标岗位', 'Target role')}</span>
              <div className="cp-ob-chip-row">
                {ROLE_PRESETS.map((preset) => {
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
                placeholder={text('例如 AI Agent 应用开发工程师', 'e.g. AI Agent Engineer')}
              />
            </div>

            <div className="cp-ob-section">
              <span className="cp-ob-section-label">{text('目标职级基准', 'Target level')}</span>
              <div className="cp-ob-level-seg" role="radiogroup" aria-label={text('目标职级', 'Target level')}>
                {LEVELS.map((lvl) => (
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
            </div>

            <div className="cp-ob-section">
              <span className="cp-ob-section-label">
                {text('近期优先攻克能力域（可多选，用于生成首批推荐题）', 'Priority focus domains (multi-select)')}
              </span>
              <div className="cp-ob-domain-grid">
                {FOCUS_DOMAINS.map((dom) => {
                  const selected = focusDomains.includes(dom.code);
                  return (
                    <button
                      key={dom.code}
                      type="button"
                      className={`cp-ob-domain-card${selected ? ' is-selected' : ''}`}
                      aria-pressed={selected}
                      onClick={() => toggleDomain(dom.code)}
                    >
                      <span className="cp-ob-domain-check" aria-hidden="true">
                        {selected ? <Icon name="check" size={11} /> : null}
                      </span>
                      <span>{text(dom.zh, dom.en)}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </section>
        )}

        {step === 3 && (
          <section className="cp-ob-card" aria-label={text('AI 模型就绪配置', 'AI model readiness')}>
            <div className="cp-ob-card-head">
              <h2>
                {llmConfigured
                  ? text('AI 模型已就绪，可直接开启工作台', 'AI model ready — you are good to go')
                  : text('一键粘贴 API Key，3 秒测通 AI 面试官', 'One-paste API key to wake your AI interviewer')}
              </h2>
              <p>
                {text(
                  '密钥采用工作区路径绑定 Fernet 加密存储，绝不明文回显，也对其他工作区不可见。',
                  'Keys are sealed with workspace-bound Fernet encryption, never echoed in plaintext, and isolated per workspace.',
                )}
              </p>
            </div>

            {llmConfigured && (
              <div className="cp-ob-ready-banner" role="status">
                <span className="cp-ob-ready-icon">
                  <ShieldCheckIcon />
                </span>
                <div className="cp-ob-ready-copy">
                  <strong>{text('AI 模型已接通 · 支持聊天精讲、6 题型实时组卷与模拟面试', 'Model connected · Chat, Live Exams & Mock Interviews ready')}</strong>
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
                {text('想改用我自己的专属 API Key (BYOK)？展开配置 ▾', 'Prefer your own private API key (BYOK)? Configure ▾')}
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
      </main>

      <footer className={`cp-ob-footer${step > 1 ? ' is-narrow' : ''}`}>
        {step === 1 ? (
          <span className="cp-ob-footer-hint">
            {text('全程可跳过，随时可在 ⌘K 或设置页重新打开向导与导览', 'Skippable anytime · Replay from ⌘K or Settings')}
          </span>
        ) : (
          <button
            type="button"
            className="cp-auth-secondary-btn"
            onClick={() => setStep((s) => (s === 3 ? 2 : 1))}
          >
            {text('← 上一步', '← Back')}
          </button>
        )}

        <div className="cp-ob-footer-actions">
          {step === 1 && (
            <button type="button" className="cp-ob-cta-btn" onClick={() => setStep(2)}>
              {text('下一步：校准目标岗位与方向 →', 'Next: Target role & focus →')}
            </button>
          )}
          {step === 2 && (
            <button
              type="button"
              className="cp-ob-cta-btn"
              disabled={savingStep2}
              onClick={() => void handleStep2Next()}
            >
              {savingStep2 ? text('正在保存…', 'Saving…') : text('保存并检测 AI 模型就绪 →', 'Save & check AI model →')}
            </button>
          )}
          {step === 3 && (
            <>
              {!llmConfigured && (
                <button type="button" className="cp-auth-secondary-btn" disabled={finishing} onClick={() => void handleFinish()}>
                  {text('先跳过，稍后再配', 'Skip for now')}
                </button>
              )}
              <button type="button" className="cp-ob-cta-btn" disabled={finishing} onClick={() => void handleFinish()}>
                {finishing
                  ? text('正在进入工作台…', 'Entering workspace…')
                  : text('完成向导，开启 30 秒界面导览 →', 'Finish & start 30s tour →')}
              </button>
            </>
          )}
        </div>
      </footer>
    </div>
  );
}
