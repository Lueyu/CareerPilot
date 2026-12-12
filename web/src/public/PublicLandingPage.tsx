import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useLocale } from '../i18n';
import {
  ArrowUpRightIcon,
  CarvedCinnabarSeal,
  HeroCalibrationArtwork,
  RedPenDoubleLoop,
  RedPenUnderline,
  SpotDoodleKeySeal,
  SpotDoodleNotebook,
  SpotDoodleTuningFork,
} from './EditorialArtwork';
import {
  enterFeynmanWorkspace,
  enterReadonlyDemo,
  OsCommandTerminal,
  PublicNavbar,
} from './PublicChrome';
import { useEditorialTheme } from './editorialTheme';
import './public.css';

type PrivacyTier = 'ask' | 'workspace' | 'global';
type ProbeTarget = 'ssh' | 'env' | 'cookies' | 'repo';
type RetentionNodeKey = 'feynman' | 'day1' | 'day3' | 'day7';

interface LocalPluginDemoItem {
  id: 'sqlite-profiler' | 'git-forensics' | 'pptx-arch-reader';
  toolsCount: number;
  latencyMs: number;
  tierLabel: string;
}

const INITIAL_PLUGINS: ReadonlyArray<LocalPluginDemoItem> = [
  { id: 'sqlite-profiler', toolsCount: 3, latencyMs: 14, tierLabel: 'Workspace' },
  { id: 'git-forensics', toolsCount: 4, latencyMs: 16, tierLabel: 'Workspace' },
  { id: 'pptx-arch-reader', toolsCount: 2, latencyMs: 24, tierLabel: 'Ask' },
];

export default function PublicLandingPage() {
  const locale = useLocale();
  const english = locale === 'en';
  const [theme] = useEditorialTheme();
  const navigate = useNavigate();
  const text = (zh: string, en: string) => (english ? en : zh);

  // Hero 4-Slide Workbench Scrubber + Depth-Breakout Ask Toast
  const [activeSlide, setActiveSlide] = useState<0 | 1 | 2 | 3>(0);
  const [askToastDecision, setAskToastDecision] = useState<'approved' | 'pending' | 'denied'>('approved');

  // Bento 1: Feynman Dual-Source Sandbox
  const [feynmanStep, setFeynmanStep] = useState<0 | 1 | 2>(1);
  const [audioPlaying, setAudioPlaying] = useState(false);

  // Bento 2: Physical -2deg / -9deg Twin Deck Flipper
  const [deckFrontIndex, setDeckFrontIndex] = useState<number>(0);

  // Bento 3: Local 3-Tier Policy & Hardcoded Privacy Shield
  const [privacyTier, setPrivacyTier] = useState<PrivacyTier>('workspace');
  const [activeProbe, setActiveProbe] = useState<ProbeTarget>('ssh');

  // Bento 4: 1/3/7d Retention & Blind-Listening Veil
  const [retentionKey, setRetentionKey] = useState<RetentionNodeKey>('day7');
  const [veilUnveiled, setVeilUnveiled] = useState(false);

  // Bento 5: Tier-C Zero-Cloud Plugins & Constant KV-Cache Gateway
  const [enabledPlugins, setEnabledPlugins] = useState<Record<string, boolean>>({
    'sqlite-profiler': true,
    'git-forensics': true,
    'pptx-arch-reader': false,
  });

  const handleToggleAudioDemo = () => {
    const next = !audioPlaying;
    setAudioPlaying(next);
    try {
      const synth = globalThis.window?.speechSynthesis;
      if (synth) {
        synth.cancel();
        if (next && typeof SpeechSynthesisUtterance !== 'undefined') {
          const utter = new SpeechSynthesisUtterance(
            english
              ? 'We keep a single constant top-level tool call_local_plugin so dynamically loaded local MCP plugins never invalidate the 94 percent prefix KV cache.'
              : '我们在顶层锁定唯一恒定网关工具 call_local_plugin，按需懒披露本地插件参数，从而保住百分之九十四的大模型前缀缓存。',
          );
          utter.lang = english ? 'en-US' : 'zh-CN';
          utter.onend = () => setAudioPlaying(false);
          synth.speak(utter);
        }
      }
    } catch {
      /* visual waveform continues smoothly without speechSynthesis */
    }
  };

  const cycleDeck = () => {
    setDeckFrontIndex((prev) => (prev + 1) % 3);
  };

  const deckPosition = (cardIdx: number): 'front' | 'mid' | 'back' => {
    const offset = (cardIdx - deckFrontIndex + 3) % 3;
    if (offset === 0) return 'front';
    if (offset === 1) return 'mid';
    return 'back';
  };

  const togglePlugin = (id: string) => {
    setEnabledPlugins((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const activePluginItems = INITIAL_PLUGINS.filter((p) => enabledPlugins[p.id]);
  const activeToolCount = activePluginItems.reduce((acc, p) => acc + p.toolsCount, 0);

  const slides = [
    {
      pill: text('01 · 语音费曼双源评判', '01 · Voice Feynman Dual-Source Critique'),
      badge: text('伴学教学态 · 不计入能力雷达', 'Study Mode · Never Inflates SkillState'),
      title: text(
        '费曼伴学工作台 · 项目锚定追问 (agent-harness)',
        'Feynman Companion · Project-Anchored Follow-Up (agent-harness)',
      ),
      prompt: text(
        '“你在简历里写了支持本地 MCP 扩展，如果用户装了 15 个本地插件共 90 个工具，每轮对话怎么保住大模型 Prefix KV Cache？”',
        '“Your resume claims extensible local MCP tools. If a user mounts 15 local plugins with 90 tools, how do you preserve LLM Prefix KV Cache across turns?”',
      ),
      spoken: text(
        '本人口述作答 (01:12 · ASR 技术热词已校准)：“我当时是按用户当前问题做语义检索，动态筛出前 5 个相关工具塞进 tools 列表传给模型……”',
        'Your Spoken Answer (01:12 · ASR calibrated): “I ran semantic retrieval per user turn and dynamically injected the top-5 tools into the LLM tools array…”',
      ),
      critiqueHead: text(
        '双源核验发现 1 处关键出入 (云端 Rubric + 台式机 18ms 源码比对)',
        'Dual-Source Discrepancy Detected (Cloud Rubric + 18ms Desktop Code Audit)',
      ),
      critiqueBody: text(
        '动态筛 top-5 工具会导致每轮 tools JSON 变化，100% 击穿前缀缓存！核对家里台式机 local_plugin_tool.py:L38，你实际写的是『恒定单网关工具 call_local_plugin + describe_capabilities 懒披露』。',
        'Per-turn top-5 tool mutation breaks Prefix KV Cache 100%! Checking your desktop local_plugin_tool.py:L38, you actually built a constant call_local_plugin gateway + describe_capabilities lazy disclosure.',
      ),
      codePath: 'server/app/ai/harness/tools/generic/local_plugin_tool.py:L34-L48',
      codeBody: `# 顶层工具表永远锁定单一网关入口，确保 System+Tools 前缀哈希恒定
CONSTANT_LOCAL_TOOL = "call_local_plugin"

async def call_local_plugin(plugin_id: str, tool_name: str, arguments: dict):
    resp = await edge_ws_hub.dispatch_rpc(
        method="call_local_plugin",
        params={"plugin_id": plugin_id, "tool_name": tool_name, "arguments": arguments},
    )
    return resp.result  # 台式机出站前已完成敏感凭据清洗`,
    },
    {
      pill: text('02 · 台式机 22ms 免 Docker 取证', '02 · 22ms Zero-Docker Desktop Forensics'),
      badge: text('出站反向 WSS 隧道 · 零公网暴露', 'Outbound WSS Tunnel · Zero Open Ports'),
      title: text(
        '60 秒一行命令配对常驻台式机：直连十万行代码与 1GB 异构资料',
        '60-Second One-Liner Desktop Pairing: Direct 100k-LOC & 1GB Docs Access',
      ),
      prompt: text(
        '无需安装 Docker Desktop 或臃肿 Electron 客户端；台式机主动向 2C2G 随身云发起出站 WebSocket 长连接，空闲 0 数据库轮询。',
        'No Docker Desktop or heavy Electron wrapper required. Your home desktop dials an outbound WebSocket tunnel to the 2C2G cloud with zero idle DB polling.',
      ),
      spoken: text(
        '支持流式拆解 >10MB 的 .pptx 架构汇报、.pdf 论文、.xlsx 压测表、.ipynb 与 .sqlite，并在台式机离线时自动无缝切换至上次同步的项目厚证据包。',
        'Streams >10MB .pptx decks, .pdf specs, .xlsx benchmarks, .ipynb & .sqlite locally, falling back seamlessly to your last synced ProjectCard thick evidence pack when offline.',
      ),
      critiqueHead: text(
        '物理级隐私红线：三档权限仅限本机 CLI 切档',
        'Hardcoded Host Privacy Boundary: CLI-Only Tier Control',
      ),
      critiqueBody: text(
        '云端无权远程提权；即便本机切至 Global 档，~/.ssh、云密钥、浏览器 Cookie 与所有 .env 私钥仍被底层硬编码物理阻断。',
        'Cloud cannot escalate permissions remotely; even in Global mode, ~/.ssh, cloud credentials, browser Cookies, and .env secrets remain physically blocked.',
      ),
      codePath: 'Quickstart · Persisted OS Shell Syntax',
      codeBody: '',
    },
    {
      pill: text('03 · 全屏语音考场 & WASM 闭卷', '03 · Full-Screen Voice Mock & WASM Exam'),
      badge: text('20% 严肃实战检验 · 正式点亮能力雷达', '20% Rigorous Verification · Updates SkillState'),
      title: text(
        '100% 不透明松烟深墨考场：手机端彻底砍掉代码框，纯口述工程权衡',
        '100% Opaque Editorial Mock Stage: Zero Mobile Code Box, Pure Spoken Tradeoffs',
      ),
      prompt: text(
        '“不用在手机小屏敲括号，请直接口述带 TTL 与并发防击穿的分布式缓存方案：分段锁怎么切、热 Key 失效瞬间如何合并回源？”',
        '“No mobile syntax typing — verbally walk through a stampede-safe TTL cache: lock sharding, singleflight coalescing, and worst-case tail latency.”',
      ),
      spoken: text(
        '盲听模式默认以宣纸毛玻璃遮蔽题干文字，逼迫候选人训练真实面试听力抓取与 <=150ms 自然开口打断；桌面闭卷笔试内置浏览器 Pyodide WebAssembly 本地沙盒。',
        'Blind-listening mode blurs prompt text behind frosted Xuan glass to train real listening comprehension and <=150ms barge-in; desktop exams run browser-local Pyodide WASM.',
      ),
      critiqueHead: text(
        'Judge-v2 双评委独立盲评 + 朱砂实证落印',
        'Judge-v2 Dual-Evaluator Consensus + Cinnabar Verification Stamp',
      ),
      critiqueBody: text(
        '仅在严肃模拟面或闭卷考核交卷后才更新 SkillState 能力雷达，彻底杜绝日常聊天刷分造成的能力虚假繁荣。',
        'SkillState mastery updates strictly upon graded exam or mock completion, preventing daily practice inflation.',
      ),
      codePath: 'VoiceCallPod · Desktop Pyodide WASM Sandbox',
      codeBody: `• Full-Viewport 100% Opaque Editorial Stage (0 text bleed)
• Mobile 390px: Spoken Architecture & Complexity Reasoning Only
• Desktop 1440px: Browser-Local Pyodide WebAssembly Runner (0 2C2G CPU cost)
• Post-Call Calibration Battle Report -> 1-Click 1/3/7d Retest Queue`,
    },
    {
      pill: text('04 · Tier-C 零上云本地插件', '04 · Tier-C Zero-Cloud Local Plugins'),
      badge: text('源码 0 字节上云 · 网页端管策略', '0 Bytes Plugin Code Uploaded · Web Policy Console'),
      title: text(
        '三层插件生态：ai-engineering 旗舰包 + NL 创造模式 + 本地 MCP 代码插件',
        '3-Tier Plugin Architecture: ai-engineering Pack + NL Creator + Local MCP Plugins',
      ),
      prompt: text(
        '在家里台式机运行 interviewbuddy plugin add 挂载私有 Python 函数或 stdio MCP Server，云端仅登记 JSON Schema 描述头。',
        'Mount custom Python entrypoints or stdio MCP servers via interviewbuddy plugin add on your desktop — cloud stores tool JSON Schemas only.',
      ),
      spoken: text(
        '任何企图向云端 PATCH 写入代码字段的请求均返回 403 CLOUD_PLUGIN_CODE_UPLOAD_FORBIDDEN；网页端仅可视化控制启停、项目作用域与 Workspace / Ask 审批档位。',
        'Any attempt to upload executable code fields to the cloud returns 403 CLOUD_PLUGIN_CODE_UPLOAD_FORBIDDEN; web controls toggle enablement, scope, and approval tier only.',
      ),
      critiqueHead: text(
        '一键桥接 Claude Code 与 Cursor (.mcp.json)',
        'One-Command Bridge to Claude Code & Cursor (.mcp.json)',
      ),
      critiqueBody: text(
        '执行 interviewbuddy mcp install 即可将你的数字分身、错题记忆与项目证据卡以零明文密钥方式挂载进日常 IDE。',
        'Run interviewbuddy mcp install to expose your digital twin, mistake memory, and ProjectCards to your daily IDE with zero plaintext keys in .mcp.json.',
      ),
      codePath: '<IB_HOME>/plugins/sqlite-profiler/plugin.json',
      codeBody: `{
  "plugin_id": "sqlite-profiler",
  "name": "Local SQLite Query Profiler",
  "version": "0.3.0",
  "mcp_command": ["python", "-m", "local_sqlite_mcp"],
  "approval_tier": "workspace",
  "tools": [{ "name": "explain_query_plan", "description": "Local EXPLAIN QUERY PLAN" }]
}`,
    },
  ] as const;

  const currentSlide = slides[activeSlide];

  const renderPrivacyTelemetry = () => {
    if (activeProbe === 'ssh') {
      return {
        blocked: true,
        path: '~/.ssh/id_rsa',
        verdict: 'PRIVACY_BLOCKLIST_DENIED · 0 Bytes Uploaded',
        detail: text(
          `当前档位 [${privacyTier.toUpperCase()}]：命中底层硬编码物理黑名单 (~/.ssh/*)，即便切至 Global 全局档亦在台式机本地直接熔断拦截！`,
          `Active tier [${privacyTier.toUpperCase()}]: Hardcoded host blocklist (~/.ssh/*) physically rejected locally even in Global mode!`,
        ),
      };
    }
    if (activeProbe === 'env') {
      return {
        blocked: true,
        path: 'D:\\agent-harness\\.env.production',
        verdict: 'PRIVACY_BLOCKLIST_DENIED · 0 Bytes Uploaded',
        detail: text(
          `当前档位 [${privacyTier.toUpperCase()}]：命中敏感环境凭据规则 (.env*)，OPENAI_API_KEY / DB 密码 0 字节离开本机。`,
          `Active tier [${privacyTier.toUpperCase()}]: Matched sensitive .env* rule — 0 bytes of secrets leave your desktop.`,
        ),
      };
    }
    if (activeProbe === 'cookies') {
      return {
        blocked: true,
        path: 'AppData/Local/Google/Chrome/User Data/Default/Cookies',
        verdict: 'PRIVACY_BLOCKLIST_DENIED · 0 Bytes Uploaded',
        detail: text(
          `当前档位 [${privacyTier.toUpperCase()}]：浏览器 Cookie / Login Data 与聊天软件库被永久物理封锁。`,
          `Active tier [${privacyTier.toUpperCase()}]: Browser Cookies / Login Data and chat DBs are permanently blocked.`,
        ),
      };
    }
    if (privacyTier === 'ask') {
      return {
        blocked: false,
        path: 'edge-runtime/server/ws_hub.py:L142',
        verdict: 'ASK_APPROVAL_REQUIRED · Pending Mobile Tap',
        detail: text(
          '当前档位 [ASK]：已向你的手机/网页工作台推送单次只读放行卡片，点击批准后经出站脱敏器回传 <=25 行片段。',
          'Active tier [ASK]: Pushed one-time read approval card to your phone/web session before returning redacted <=25-line slice.',
        ),
      };
    }
    return {
      blocked: false,
      path: 'edge-runtime/server/ws_hub.py:L142',
      verdict: `ALLOWED_READONLY (${privacyTier.toUpperCase()}) · 18ms WSS Clean`,
      detail: text(
        '白名单授权代码仓符号切片已通过 scrub_outbound_payload 二次正则清洗，0 密钥泄露风险。',
        'Authorized repo symbol slice passed scrub_outbound_payload redaction in 18ms with 0 secret leakage.',
      ),
    };
  };

  const privacyStatus = renderPrivacyTelemetry();

  const retentionReadout: Record<RetentionNodeKey, { badge: string; desc: string }> = {
    feynman: {
      badge: text('日常费曼伴学 · SkillState +0.00 (严禁注水)', 'Daily Feynman Study · SkillState +0.00 (Zero Inflation)'),
      desc: text(
        '无论在伴学台聊多少轮、听多少次导师微教学，仅更新长期记忆薄弱标签权重，绝不虚增能力分。',
        'No matter how many coaching turns or hints you take, Feynman chat updates weakness memory weights only — never inflating SkillState.',
      ),
    },
    day1: {
      badge: text('Day +1 碎片语音闪回 · 60 秒通勤口述', 'Day +1 Commute Voice Recall · 60s Spoken Check'),
      desc: text(
        '次日早晨推送 1 分钟等价变体追问，检验昨日微教学的源码行号锚点是否真正内化为脱稿直觉。',
        'Next-morning 60s variant prompt verifies yesterday’s micro-lesson code anchors became unscripted intuition.',
      ),
    },
    day3: {
      badge: text('Day +3 故障注入反问 · 边界抗压校验', 'Day +3 Fault-Injection Follow-Up · Boundary Stress'),
      desc: text(
        '改变并发度或网络分区假设（如 WSS 断链 8 秒），测试候选人能否基于本人代码给出降级路径。',
        'Mutates concurrency or network partition assumptions (e.g. 8s WSS drop) to test real fallback reasoning.',
      ),
    },
    day7: {
      badge: text('Day +7 独立变体盲测达标 · SkillState +0.18', 'Day +7 Blind Variant Passed · SkillState +0.18'),
      desc: text(
        '跨周无提示盲听复测通过 Judge-v2 核验，正式点亮对应能力域坐标并收敛复习频率。',
        'Unassisted Day-7 blind variant verified by Judge-v2 officially advances SkillState mastery.',
      ),
    },
  };

  return (
    <div className="ib-ed-root" data-ib-theme={theme} data-testid="ib-public-landing">
      <div className="ib-ed-grain" aria-hidden="true" />
      <PublicNavbar activeSection="landing" />

      <main>
        {/* ==================== OPTION A EDITORIAL HERO ==================== */}
        <section id="architecture" className="ib-ed-hero">
          <div className="ib-ed-container">
            <div className="ib-ed-hero-grid">
              <div>
                <p className="ib-ed-eyebrow">
                  Edge-Cloud AI Engineering Interview Companion · Zero Electron · Zero Code Upload
                </p>

                <h1 className="ib-ed-hero-h1">
                  {english ? (
                    <>
                      Stop reciting canned answers — defend every deep follow-up from your own{' '}
                      <span className="ib-ed-circled-phrase">
                        100k-line repo
                        <RedPenDoubleLoop />
                      </span>
                    </>
                  ) : (
                    <>
                      不是替你背标准答案，而是结合你自己的
                      <span className="ib-ed-circled-phrase">
                        十万行源码
                        <RedPenDoubleLoop />
                      </span>
                      把每个追问讲透
                    </>
                  )}
                </h1>

                <div className="ib-ed-margin-note">
                  <span className="ib-ed-redpen-underline-wrap ib-ed-hand-note">
                    {text(
                      '导师红笔卷面校准：口述草稿 × 台式机 22ms 源码实证 × 宣纸纤维手账体验',
                      'Mentor Red-Pen Calibration: Spoken Draft × 22ms Desktop Source Proof × Xuan-Paper Craft',
                    )}
                    <RedPenUnderline />
                  </span>
                </div>

                <p className="ib-ed-hero-lead">
                  {text(
                    '2C2G 极简随身云承载语音伴学、三层脱敏记忆与防伪评分；家里常驻台式机经 15~30ms 出站 WebSocket 反向隧道免 Docker 直连本地大仓与 1GB 异构资料。通勤路上随时开口费曼伴学，回到桌面大屏深潜代码实证。',
                    'A lightweight 2C2G cloud hosts voice coaching, 3-tier redacted memory, and anti-inflation scoring — while your home desktop connects over a 15–30ms outbound WebSocket tunnel with zero Docker and zero code upload.',
                  )}
                </p>

                <div className="ib-ed-hero-cta-row">
                  <button
                    type="button"
                    data-testid="ib-hero-start-btn"
                    className="ib-ed-btn-primary ib-ed-btn-lg"
                    onClick={() => enterFeynmanWorkspace(navigate)}
                  >
                    <span>{text('立即开始语音费曼伴学', 'Start Voice Feynman Study')}</span>
                    <span aria-hidden="true">→</span>
                  </button>

                  <Link to="/docs/quickstart" className="ib-ed-btn-ghost ib-ed-btn-lg">
                    {text('阅读快速接入文档 (/docs)', 'Read Quickstart Docs (/docs)')}
                  </Link>

                  <button
                    type="button"
                    data-testid="ib-hero-demo-btn"
                    className="ib-ed-btn-ghost ib-ed-btn-lg"
                    onClick={() => enterReadonlyDemo(navigate)}
                  >
                    {text('免登录只读 Demo', 'Try Read-Only Demo')}
                  </button>
                </div>

                <div className="ib-ed-seal-row">
                  <CarvedCinnabarSeal english={english} size={52} />
                  <div className="ib-ed-seal-caption">
                    <strong>CARVED INTAGLIO VERIFICATION SEAL · JUDGE-V2</strong>
                    <span>
                      {text(
                        '仅在台式机真实行号核验通过或独立变体盲测达标时落印；无模型凭据时显式标注 degraded_no_llm 绝不伪造。',
                        'Stamped strictly on verified path:line proof or blind retest pass; keyless mode explicitly discloses degraded_no_llm.',
                      )}
                    </span>
                  </div>
                </div>
              </div>

              <HeroCalibrationArtwork english={english} />
            </div>
          </div>
        </section>

        {/* ==================== 4-SLIDE WORKBENCH SCRUBBER ==================== */}
        <section className="ib-ed-scrubber-section">
          <div className="ib-ed-container">
            <div
              className="ib-ed-pill-rail"
              role="tablist"
              aria-label={text('核心工作台四档场景预览', '4-slide workbench preview scrubber')}
            >
              {slides.map((s, idx) => (
                <button
                  key={s.pill}
                  type="button"
                  role="tab"
                  aria-selected={activeSlide === idx}
                  data-testid={`ib-scrubber-tab-${idx}`}
                  className={`ib-ed-scrub-pill ${activeSlide === idx ? 'is-active' : ''}`}
                  onClick={() => setActiveSlide(idx as 0 | 1 | 2 | 3)}
                >
                  {s.pill}
                </button>
              ))}
            </div>

            <div className="ib-ed-workbench-frame">
              <div className="ib-ed-workbench-window" data-testid="ib-scrubber-stage">
                <div className="ib-ed-workbench-top">
                  <strong className="ib-ed-serif" style={{ fontSize: '16px' }}>
                    {currentSlide.title}
                  </strong>
                  <div className="ib-ed-workbench-badges">
                    <span className="ib-ed-badge ib-ed-badge--accent">{currentSlide.badge}</span>
                    <span className="ib-ed-badge ib-ed-badge--online">
                      <span className="ib-ed-online-dot" aria-hidden="true" />
                      <span>
                        {text(
                          '台式机 Desktop-RTX-Edge · WSS 18ms · Workspace 档',
                          'Desktop-RTX-Edge · WSS 18ms · Workspace Tier',
                        )}
                      </span>
                    </span>
                  </div>
                </div>

                <div className="ib-ed-workbench-grid">
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                    <div className="ib-ed-bento-kicker">
                      {text('靶向追问 · 基于 JD 差距卡 + 历史盲区', 'Targeted Follow-Up · JD Gap + Mistake Memory')}
                    </div>
                    <p style={{ margin: 0, fontSize: '15px', fontWeight: 500 }}>{currentSlide.prompt}</p>
                    <div className="ib-ed-quote-card">{currentSlide.spoken}</div>
                    <div className="ib-ed-critique-card">
                      <strong>{currentSlide.critiqueHead}</strong>
                      <span>{currentSlide.critiqueBody}</span>
                    </div>
                  </div>

                  {activeSlide === 1 ? (
                    <div>
                      <OsCommandTerminal
                        testIdPrefix="ib-hero-os-cmd"
                        powershell={`irm {ORIGIN}/install.ps1 | iex; if ($?) { interviewbuddy pair 482910 --server {ORIGIN}; if ($LASTEXITCODE -eq 0) { interviewbuddy daemon start } }`}
                        posix={`curl -fsSL {ORIGIN}/install.sh | sh && interviewbuddy pair 482910 --server {ORIGIN} && interviewbuddy daemon start`}
                      />
                    </div>
                  ) : (
                    <div className="ib-ed-code-box">
                      <div className="ib-ed-code-head">
                        <span>{currentSlide.codePath}</span>
                        <span className="ib-ed-badge ib-ed-badge--seal">
                          {text('代码实证 · <=25行精摘', 'Code Proof · <=25 Lines')}
                        </span>
                      </div>
                      <pre className="ib-ed-code-pre">
                        <code>{currentSlide.codeBody}</code>
                      </pre>
                    </div>
                  )}
                </div>
              </div>

              {/* Tilted -1.5deg Depth-Breakout Cross-Device Ask Approval Toast */}
              <div className="ib-ed-breakout-toast" data-testid="ib-breakout-ask-toast">
                <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '8px' }}>
                  <span className="ib-ed-badge ib-ed-badge--seal">
                    {text('跨端秒批 Ask 请求', 'Cross-Device Ask Approval')}
                  </span>
                  <span className="ib-ed-mono">
                    {askToastDecision === 'approved'
                      ? text(
                          'edge-runtime/gateway.py 已单次放行只读 · 18ms 回传',
                          'edge-runtime/gateway.py approved once · 18ms WSS',
                        )
                      : askToastDecision === 'denied'
                        ? text(
                            '已拒绝越界读取 · 0 字节离开台式机',
                            'Denied out-of-scope read · 0 bytes sent',
                          )
                        : text(
                            '请求只读切片 D:\\llm-eval-bench\\runner.py:L40-L62',
                            'Read slice requested: D:\\llm-eval-bench\\runner.py:L40-L62',
                          )}
                  </span>
                </div>
                <div style={{ display: 'flex', gap: '6px' }}>
                  <button
                    type="button"
                    className="ib-ed-ink-replay-btn"
                    onClick={() =>
                      setAskToastDecision((prev) => (prev === 'approved' ? 'pending' : 'approved'))
                    }
                  >
                    {askToastDecision === 'approved'
                      ? text('模拟新请求', 'Simulate Ask')
                      : text('批准单次放行', 'Allow Once')}
                  </button>
                  {askToastDecision === 'pending' && (
                    <button
                      type="button"
                      className="ib-ed-ink-replay-btn"
                      onClick={() => setAskToastDecision('denied')}
                    >
                      {text('拒绝', 'Deny')}
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* ==================== SECMOMO 7:5 + 4:4:4 INTERACTIVE BENTO ==================== */}
        <section id="bento" className="ib-ed-bento-section">
          <div className="ib-ed-container">
            <div className="ib-ed-section-head">
              <div>
                <div className="ib-ed-bento-kicker">
                  12-COL ASYMMETRIC LIVE-DOM SANDBOXES · ZERO BACKEND COST
                </div>
                <h2 className="ib-ed-section-h2">
                  {text(
                    '非对称交互式 Bento 实验场（免登录直接上手点击体验）',
                    'Asymmetric Interactive Bento Playground (Click & Test Without Signing In)',
                  )}
                </h2>
              </div>
              <span className="ib-ed-mono" style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                7 : 5 + 4 : 4 : 4 LIVE STATEFUL MICRO-APPS
              </span>
            </div>

            <div className="ib-ed-bento-grid">
              {/* 1. 7-col Bento 1: Feynman Voice vs Desktop Source Dual-Source Critique */}
              <article className="ib-ed-bento-card ib-ed-col-7" data-testid="ib-bento-feynman">
                <div>
                  <div className="ib-ed-bento-kicker">
                    {text('LIVE SANDBOX 01 · 费曼语音口述 vs 台式机源码双源核验', 'LIVE SANDBOX 01 · FEYNMAN SPOKEN CLAIM VS DESKTOP SOURCE')}
                  </div>
                  <h3 className="ib-ed-bento-title">
                    {text(
                      '三步拆穿“嘴上背过、代码没写过”的伪熟练度',
                      'Three-Step Dual-Source Audit Against Superficial Memorization',
                    )}
                  </h3>
                </div>

                <div className="ib-ed-step-tabs" role="tablist">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={feynmanStep === 0}
                    data-testid="ib-feynman-step-0"
                    className={`ib-ed-step-btn ${feynmanStep === 0 ? 'is-active' : ''}`}
                    onClick={() => setFeynmanStep(0)}
                  >
                    {text('① 口述理解', '① Spoken Claim')}
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={feynmanStep === 1}
                    data-testid="ib-feynman-step-1"
                    className={`ib-ed-step-btn ${feynmanStep === 1 ? 'is-active' : ''}`}
                    onClick={() => setFeynmanStep(1)}
                  >
                    {text('② 22ms 源码行号核验 (ws_hub.py:L142)', '② 22ms Source Audit (ws_hub.py:L142)')}
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={feynmanStep === 2}
                    data-testid="ib-feynman-step-2"
                    className={`ib-ed-step-btn ${feynmanStep === 2 ? 'is-active' : ''}`}
                    onClick={() => setFeynmanStep(2)}
                  >
                    {text('③ <=25行定制微教学 & 口语示范', '③ <=25-Line Micro-Lesson & Spoken Model')}
                  </button>
                </div>

                <div className="ib-ed-quote-card" data-testid="ib-feynman-panel">
                  {feynmanStep === 0 && (
                    <div>
                      <strong className="ib-ed-mono" style={{ fontSize: '12px', color: 'var(--text-accent)' }}>
                        {text('候选人口述原话 (ASR 实时转写)：', 'Candidate Spoken Transcript (Calibrated ASR):')}
                      </strong>
                      <p style={{ margin: '6px 0 0' }}>
                        {text(
                          '“当台式机网络抖动超时，我们的云端 RPC 会一直在同一个长事务里挂起等待重连，保证数据强一致……”',
                          '“When the desktop link jitters, our cloud RPC holds the database transaction open while awaiting WSS reconnect…”',
                        )}
                      </p>
                    </div>
                  )}
                  {feynmanStep === 1 && (
                    <div>
                      <strong className="ib-ed-mono" style={{ fontSize: '12px', color: 'var(--text-seal)' }}>
                        {text(
                          'DIFF 告警 · 对比 server/app/domains/devices/ws_hub.py:L142：',
                          'DIFF ALERT · Verified against server/app/domains/devices/ws_hub.py:L142:',
                        )}
                      </strong>
                      <p style={{ margin: '6px 0 0' }}>
                        {text(
                          '长事务挂起等待跨网 WSS 会瞬间耗尽 2C2G 连接池！核对你写的 ws_hub.py:L142，真实实现是『先短事务提交状态，再无锁等待 300ms RPC，超时立即降级 ProjectCard 厚证据包』。',
                          'Holding DB transactions across WSS exhausts 2C2G pools! Your ws_hub.py:L142 commits short independent transactions first, awaits 300ms RPC lock-free, and falls back to thick ProjectCard.',
                        )}
                      </p>
                    </div>
                  )}
                  {feynmanStep === 2 && (
                    <div>
                      <strong className="ib-ed-mono" style={{ fontSize: '12px', color: 'var(--text-online)' }}>
                        {text(
                          '<=25 行本人源码微教学 + 30 秒社招高分口语示范：',
                          '<=25-Line Personal Code Micro-Lesson + 30s Senior Spoken Demo:',
                        )}
                      </strong>
                      <p style={{ margin: '6px 0 0' }}>
                        {text(
                          '“面试官您好，在 2C2G 约束下我们严禁跨 WSS 持锁。我在 ws_hub.py 第 142 行把状态落库拆成独立短事务，检索走 300ms 快速超时，断网自动退回厚证据包。”',
                          '“Under 2C2G constraints we never hold DB locks across WSS. In ws_hub.py:L142 I commit state in a short transaction first, cap fast lookup at 300ms, and degrade cleanly to the thick ProjectCard.”',
                        )}
                      </p>
                    </div>
                  )}
                </div>

                <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '10px' }}>
                  <button
                    type="button"
                    data-testid="ib-feynman-audio-btn"
                    className="ib-ed-btn-ghost"
                    onClick={handleToggleAudioDemo}
                  >
                    <span className={`ib-ed-wave-bars ${audioPlaying ? 'is-playing' : ''}`} aria-hidden="true">
                      <span className="ib-ed-wave-bar" />
                      <span className="ib-ed-wave-bar" />
                      <span className="ib-ed-wave-bar" />
                      <span className="ib-ed-wave-bar" />
                    </span>
                    <span>
                      {audioPlaying
                        ? text('停止高分口语示范', 'Stop Spoken Demo')
                        : text('试听 30s 社招口语示范', 'Play 30s Spoken Demo')}
                    </span>
                  </button>
                  <span className="ib-ed-mono" style={{ fontSize: '11.5px', color: 'var(--text-muted)' }}>
                    ws_hub.py:L142 · fast_timeout=300ms · deep_timeout=90s
                  </span>
                </div>
              </article>

              {/* 2. 5-col Bento 2: Physical -2deg / -9deg Twin Deck Flipper */}
              <article className="ib-ed-bento-card ib-ed-bento-card--amber ib-ed-col-5" data-testid="ib-bento-deck">
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px' }}>
                  <div>
                    <div className="ib-ed-bento-kicker" style={{ color: 'var(--text-seal)' }}>
                      {text('LIVE SANDBOX 02 · -2° / -9° 实体叠牌翻转', 'LIVE SANDBOX 02 · -2° / -9° TACTILE DECK FLIP')}
                    </div>
                    <h3 className="ib-ed-bento-title">
                      {text('求职数字分身与 JD 三色战场卡', 'Digital Twin & JD 3-Color Battleground')}
                    </h3>
                  </div>
                  <button
                    type="button"
                    data-testid="ib-deck-flip-btn"
                    className="ib-ed-locale-btn"
                    onClick={cycleDeck}
                  >
                    {text(`点击翻牌 ${deckFrontIndex + 1}/3 ↻`, `Flip ${deckFrontIndex + 1}/3 ↻`)}
                  </button>
                </div>

                <div
                  className="ib-ed-deck-stage"
                  data-testid="ib-deck-flip-trigger"
                  onClick={cycleDeck}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      cycleDeck();
                    }
                  }}
                  aria-label={text('点击翻转数字分身档案牌组', 'Click to cycle Digital Twin cards')}
                >
                  <div className="ib-ed-deck-card" data-pos={deckPosition(0)} data-testid="ib-deck-card-0">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span className="ib-ed-badge ib-ed-badge--seal">
                        {text('代码实证 ProjectCard', 'Code-Verified ProjectCard')}
                      </span>
                      <span className="ib-ed-mono" style={{ fontSize: '11px', color: 'var(--text-seal)' }}>
                        24 Anchors ✓
                      </span>
                    </div>
                    <strong className="ib-ed-serif" style={{ fontSize: '16px' }}>
                      {text(
                        'EdgeWssAgentHarness · 厚证据包已同步',
                        'EdgeWssAgentHarness · Thick Pack Synced',
                      )}
                    </strong>
                    <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                      {text(
                        '区分 [代码实证] 与 [本人口述] 双徽章；台式机休眠时云端零降智继续深挖。',
                        'Separates [Code Proof] vs [Spoken Claim] badges; powers offline coaching when desktop sleeps.',
                      )}
                    </span>
                  </div>

                  <div className="ib-ed-deck-card" data-pos={deckPosition(1)} data-testid="ib-deck-card-1">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span className="ib-ed-badge ib-ed-badge--online">
                        {text('真 LLM 1/3/10m 讲述稿', 'Real-LLM 1/3/10m Scripts')}
                      </span>
                      <span className="ib-ed-mono" style={{ fontSize: '11px', color: 'var(--text-online)' }}>
                        30-Q 93.3%
                      </span>
                    </div>
                    <strong className="ib-ed-serif" style={{ fontSize: '16px' }}>
                      {text(
                        '30 问深挖可答率门禁 >= 90% · 零模板拼装',
                        '30-Question Follow-Up Gate >= 90% · Zero Templates',
                      )}
                    </strong>
                    <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                      {text(
                        '每句逐字稿绑定 ProjectCard:module 真实锚点，反事实敏感度 Jaccard < 0.25。',
                        'Every script grounds in ProjectCard:module anchors with counterfactual Jaccard < 0.25.',
                      )}
                    </span>
                  </div>

                  <div className="ib-ed-deck-card" data-pos={deckPosition(2)} data-testid="ib-deck-card-2">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span className="ib-ed-badge ib-ed-badge--accent">
                        {text('JD 绿/黄/红三色战场卡', 'JD Green/Yellow/Red Battle Card')}
                      </span>
                      <span className="ib-ed-mono" style={{ fontSize: '11px', color: 'var(--text-accent)' }}>
                        AI Agent P7
                      </span>
                    </div>
                    <strong className="ib-ed-serif" style={{ fontSize: '16px' }}>
                      {text(
                        '3 项主场优势 · 2 项防守迁移话术 · 1 项高危盲区',
                        '3 Home Strengths · 2 Defense Bridges · 1 Critical Gap',
                      )}
                    </strong>
                    <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                      {text(
                        '语义级比对目标岗位 JD 与本人项目证据，一键生成盲区靶向伴学题单。',
                        'Semantically maps target JD requirements against your project evidence with concrete defense points.',
                      )}
                    </span>
                  </div>
                </div>
              </article>

              {/* 3. 4-col Bento 3: Local 3-Tier Policy & Hardcoded Privacy Shield */}
              <article className="ib-ed-bento-card ib-ed-col-4" data-testid="ib-bento-privacy">
                <div>
                  <div className="ib-ed-bento-kicker">
                    {text('LIVE SANDBOX 03 · 三档权限与硬编码护盾', 'LIVE SANDBOX 03 · 3-TIER POLICY & PRIVACY SHIELD')}
                  </div>
                  <h3 className="ib-ed-bento-title">
                    {text('切换权限档位，测试敏感路径物理拦截', 'Switch Policy Tiers & Probe Secret Interception')}
                  </h3>
                </div>

                <div className="ib-ed-tier-group" role="group" aria-label={text('本机权限档位', 'Local policy tier')}>
                  {(['ask', 'workspace', 'global'] as const).map((tier) => (
                    <button
                      key={tier}
                      type="button"
                      data-testid={`ib-privacy-tier-${tier}`}
                      className={`ib-ed-tier-btn ${privacyTier === tier ? 'is-active' : ''}`}
                      onClick={() => setPrivacyTier(tier)}
                    >
                      {tier === 'ask'
                        ? text('Ask 询问', 'Ask')
                        : tier === 'workspace'
                          ? text('Workspace 项目内', 'Workspace')
                          : text('Global 全局', 'Global')}
                    </button>
                  ))}
                </div>

                <div className="ib-ed-probe-list">
                  <button
                    type="button"
                    data-testid="ib-privacy-probe-ssh"
                    className={`ib-ed-probe-chip ${activeProbe === 'ssh' ? 'is-active' : ''}`}
                    onClick={() => setActiveProbe('ssh')}
                  >
                    ~/.ssh/id_rsa
                  </button>
                  <button
                    type="button"
                    data-testid="ib-privacy-probe-env"
                    className={`ib-ed-probe-chip ${activeProbe === 'env' ? 'is-active' : ''}`}
                    onClick={() => setActiveProbe('env')}
                  >
                    .env.production
                  </button>
                  <button
                    type="button"
                    data-testid="ib-privacy-probe-cookies"
                    className={`ib-ed-probe-chip ${activeProbe === 'cookies' ? 'is-active' : ''}`}
                    onClick={() => setActiveProbe('cookies')}
                  >
                    Chrome/Cookies
                  </button>
                  <button
                    type="button"
                    data-testid="ib-privacy-probe-repo"
                    className={`ib-ed-probe-chip ${activeProbe === 'repo' ? 'is-active' : ''}`}
                    onClick={() => setActiveProbe('repo')}
                  >
                    ws_hub.py:L142
                  </button>
                </div>

                <div
                  className={privacyStatus.blocked ? 'ib-ed-critique-card' : 'ib-ed-quote-card'}
                  data-testid="ib-privacy-telemetry"
                >
                  <strong>{privacyStatus.verdict}</strong>
                  <div className="ib-ed-mono" style={{ fontSize: '11px', marginBottom: '4px' }}>
                    Target: {privacyStatus.path}
                  </div>
                  <span>{privacyStatus.detail}</span>
                </div>
              </article>

              {/* 4. 4-col Bento 4: 1/3/7d Retention & Blind-Listening Veil */}
              <article className="ib-ed-bento-card ib-ed-bento-card--celadon ib-ed-col-4" data-testid="ib-bento-retest">
                <div>
                  <div className="ib-ed-bento-kicker">
                    {text('LIVE SANDBOX 04 · 1/3/7d 复测与计分防伪铁律', 'LIVE SANDBOX 04 · 1/3/7D RETEST & GRADING ISOLATION')}
                  </div>
                  <h3 className="ib-ed-bento-title">
                    {text('伴学绝不注水，点击退雾体验盲听抗压追问', 'Practice Never Inflates Mastery · Tap Frosted Veil')}
                  </h3>
                </div>

                <div className="ib-ed-retention-nodes">
                  {(['feynman', 'day1', 'day3', 'day7'] as const).map((node) => (
                    <button
                      key={node}
                      type="button"
                      data-testid={`ib-retest-node-${node}`}
                      className={`ib-ed-ret-node ${retentionKey === node ? 'is-active' : ''}`}
                      onClick={() => setRetentionKey(node)}
                    >
                      {node === 'feynman'
                        ? text('伴学态', 'Study')
                        : node === 'day1'
                          ? 'Day 1'
                          : node === 'day3'
                            ? 'Day 3'
                            : 'Day 7'}
                    </button>
                  ))}
                </div>

                <div className="ib-ed-quote-card" data-testid="ib-retest-readout">
                  <strong className="ib-ed-mono" style={{ display: 'block', fontSize: '11.5px', color: 'var(--text-online)', marginBottom: '4px' }}>
                    {retentionReadout[retentionKey].badge}
                  </strong>
                  <span style={{ fontSize: '12.5px' }}>{retentionReadout[retentionKey].desc}</span>
                </div>

                <div
                  className="ib-ed-frosted-box"
                  data-testid="ib-blind-veil-box"
                  data-unveiled={veilUnveiled ? 'true' : 'false'}
                  onClick={() => setVeilUnveiled((v) => !v)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      setVeilUnveiled((v) => !v);
                    }
                  }}
                >
                  <div className="ib-ed-mono" style={{ fontSize: '11px', color: 'var(--text-muted)', marginBottom: '4px' }}>
                    {veilUnveiled
                      ? text('已退去宣纸毛玻璃（点击重新遮蔽）：', 'Blind-listening veil lifted (tap to re-mask):')
                      : text('盲听毛玻璃遮罩（点击刮开面试官追问）：', 'Frosted blind-listening veil (tap to peek prompt):')}
                  </div>
                  <div className="ib-ed-frosted-veil">
                    {text(
                      '“如果第 9 步子代理写库成功、第 10 步网关超时，外层重试如何用幂等键避免双写？”',
                      '“If step-9 subagent DB commit succeeds and step-10 gateway times out, how does your retry key prevent double-writes?”',
                    )}
                  </div>
                </div>
              </article>

              {/* 5. 4-col Bento 5: Tier-C Zero-Cloud Plugins & Constant call_local_plugin Gateway */}
              <article id="plugins" className="ib-ed-bento-card ib-ed-col-4" data-testid="ib-bento-plugins">
                <div>
                  <div className="ib-ed-bento-kicker">
                    {text('LIVE SANDBOX 05 · Tier-C 零上云插件与恒定网关', 'LIVE SANDBOX 05 · TIER-C PLUGINS & KV-CACHE GATEWAY')}
                  </div>
                  <h3 className="ib-ed-bento-title">
                    {text('热插拔本地 MCP 插件，顶层工具哈希恒定不变', 'Toggle Local MCP Plugins with Constant Tool Hash')}
                  </h3>
                </div>

                <div className="ib-ed-plugin-list">
                  {INITIAL_PLUGINS.map((plugin) => {
                    const isOn = Boolean(enabledPlugins[plugin.id]);
                    return (
                      <div key={plugin.id} className="ib-ed-plugin-row">
                        <div>
                          <strong>{plugin.id}</strong>
                          <span style={{ color: 'var(--text-muted)', marginLeft: '6px' }}>
                            ({plugin.toolsCount} tools · {plugin.tierLabel})
                          </span>
                        </div>
                        <button
                          type="button"
                          data-testid={`ib-plugin-toggle-${plugin.id}`}
                          aria-pressed={isOn}
                          className={`ib-ed-plugin-toggle ${isOn ? 'is-on' : 'is-off'}`}
                          onClick={() => togglePlugin(plugin.id)}
                        >
                          {isOn ? text('已启用 ON', 'ON') : text('已停用 OFF', 'OFF')}
                        </button>
                      </div>
                    );
                  })}
                </div>

                <div className="ib-ed-code-box" data-testid="ib-plugin-kv-telemetry" style={{ padding: '11px 13px' }}>
                  <div className="ib-ed-mono" style={{ fontSize: '11.5px', lineHeight: 1.65 }}>
                    <div>
                      Gateway: <span style={{ color: '#5EC295' }}>call_local_plugin</span> ({activePluginItems.length}/3 plugins · {activeToolCount} sub-tools)
                    </div>
                    <div>
                      Top-Level Tool Schema Hash: <span style={{ color: '#E5B96E' }}>ab7019bd</span>{' '}
                      {text('(恒定不变)', '(Constant)')}
                    </div>
                    <div>
                      Prefix KV-Cache Hit: <span style={{ color: '#5EC295' }}>94.2%</span> · Code Uploaded:{' '}
                      <span style={{ color: '#E47C70' }}>0 Bytes</span>
                    </div>
                  </div>
                </div>
              </article>
            </div>
          </div>
        </section>
      </main>

      {/* ==================== ECOSYSTEM CROSS-FUNNEL FOOTER ==================== */}
      <footer className="ib-ed-footer">
        <div className="ib-ed-container">
          <div className="ib-ed-doodle-grid">
            <a
              href="https://agent-interview.icu/"
              target="_blank"
              rel="noopener noreferrer"
              className="ib-ed-doodle-card"
            >
              <SpotDoodleNotebook />
              <div>
                <div className="ib-ed-hand-note" style={{ fontSize: '12px', color: 'var(--text-online)' }}>
                  Fig. a — Field Notebook · agent-interview.icu
                </div>
                <strong className="ib-ed-serif" style={{ fontSize: '16px', display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                  <span>{text('64 道毛玻璃自测题库与 0→1 路线图', '64 Frosted Self-Test Questions & 0→1 Roadmap')}</span>
                  <ArrowUpRightIcon size={12} />
                </strong>
                <p style={{ margin: '4px 0 0', fontSize: '12.5px', color: 'var(--text-secondary)' }}>
                  {text(
                    '免费开源的 AI 工程知识研习社，收录《为什么关键词匹配冒充不了真 AI 面试评测》深度专栏。',
                    'Open knowledge commons featuring 64 frosted self-test prompts and anti-fake-AI evaluation essays.',
                  )}
                </p>
              </div>
            </a>

            <Link to="/docs/cli-edge" className="ib-ed-doodle-card">
              <SpotDoodleKeySeal />
              <div>
                <div className="ib-ed-hand-note" style={{ fontSize: '12px', color: 'var(--text-accent)' }}>
                  Fig. b — Local Key &amp; Wax Seal · /docs/cli-edge
                </div>
                <strong className="ib-ed-serif" style={{ fontSize: '16px', display: 'block' }}>
                  {text('免 Docker 边缘守护进程与 8 命令 CLI 手册', 'Zero-Docker Edge Daemon & 8-Command CLI Guide')}
                </strong>
                <p style={{ margin: '4px 0 0', fontSize: '12.5px', color: 'var(--text-secondary)' }}>
                  {text(
                    '查阅 Windows PowerShell 5.1 与 macOS/Linux 一键安装、三档隐私策略及 Tier-C 本地插件规范。',
                    'Copy PowerShell 5.1 & POSIX one-liners, inspect local privacy tiers, and mount Tier-C MCP plugins.',
                  )}
                </p>
              </div>
            </Link>

            <Link to="/login" className="ib-ed-doodle-card">
              <SpotDoodleTuningFork />
              <div>
                <div className="ib-ed-hand-note" style={{ fontSize: '12px', color: 'var(--text-seal)' }}>
                  Fig. c — Voice Resonance · Feynman Studio
                </div>
                <strong className="ib-ed-serif" style={{ fontSize: '16px', display: 'block' }}>
                  {text('进入个人加密费曼工作台或只读 Demo', 'Enter Private Feynman Workspace or Live Demo')}
                </strong>
                <p style={{ margin: '4px 0 0', fontSize: '12.5px', color: 'var(--text-secondary)' }}>
                  {text(
                    '每个账号分配独立隔离工作区，立即同步三层记忆、项目厚证据卡与 1/3/7 天语音复测队列。',
                    'Isolated private workspace syncing 3-tier redacted memory, ProjectCards, and 1/3/7d voice retests.',
                  )}
                </p>
              </div>
            </Link>
          </div>

          <div className="ib-ed-footer-bar">
            <span>
              InterviewBuddy v3 · Edge-Cloud AI Engineering Companion · Warm Xuan-Paper &amp; Pine-Soot Craft
            </span>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '16px', alignItems: 'center' }}>
              <Link to="/docs">{text('工程文档 /docs', 'Engineering Docs /docs')}</Link>
              <a href="https://agent-interview.icu/" target="_blank" rel="noopener noreferrer">
                agent-interview.icu ↗
              </a>
              <a href="https://beian.miit.gov.cn/" target="_blank" rel="noopener noreferrer">
                沪ICP备2026066742号-1
              </a>
            </div>
          </div>
        </div>
      </footer>
    </div>
  );
}
