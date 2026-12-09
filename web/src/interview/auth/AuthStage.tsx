import type { ReactNode } from 'react';
import { setLocale, useLocale } from '../../i18n';
import { useInterviewAppearance } from '../appearance';
import { BrandEmblem } from '../kit/BrandEmblem';
import { EvidenceGauge, type GaugeDomain } from '../kit/EvidenceGauge';
import { Icon } from '../kit/Icon';
import { useSpotlightHover } from '../kit/tactileFeedback';

const PREVIEW_DOMAINS: ReadonlyArray<GaugeDomain> = [
  { key: 'core', name: '岗位专业力', current: 4.1, target: 4.0, status: 'PASS' },
  { key: 'case', name: '案例拆解', current: 4.0, target: 4.0, status: 'PASS' },
  { key: 'data', name: '数据推演', current: 3.1, target: 4.0, status: 'PARTIAL' },
  { key: 'exec', name: '方案落地', current: 2.3, target: 4.0, status: 'GAP' },
  { key: 'risk', name: '风险权衡', current: null, target: 4.0, status: 'UNKNOWN' },
  { key: 'comm', name: '结构化表达', current: null, target: 4.0, status: 'UNKNOWN' },
];

export default function AuthStage({ children }: { children: ReactNode }) {
  const locale = useLocale();
  const english = locale === 'en';
  const { dark, setPreference } = useInterviewAppearance();
  const spotlight = useSpotlightHover();
  const text = (zh: string, en: string) => (english ? en : zh);

  return (
    <div className="cp-auth-root" data-testid="cp-auth-stage">
      <div className="cp-auth-blueprint-arc" aria-hidden="true" />
      <div className="cp-auth-split">
        {/* Left 56% Brand Optical Stage */}
        <section className="cp-auth-stage" aria-label={text('InterviewBuddy 产品介绍', 'InterviewBuddy overview')}>
          <div className="cp-auth-brand-row">
            <BrandEmblem size={36} />
            <span className="cp-auth-brand-name">InterviewBuddy</span>
            <span className="cp-auth-version-pill">
              {text('v4.7 · 实证进阶工作台', 'v4.7 · Evidence Workbench')}
            </span>
          </div>

          <div className="cp-auth-hero-stack">
            <div className="cp-auth-hero-copy">
              <h1>
                {text('用真实作答，校准你的', 'Calibrate your target role')}
                <br />
                {text('全行业岗位面试实力', 'with real, verifiable evidence')}
              </h1>
              <p>
                {text(
                  '覆盖技术研发、产品运营、金融咨询、公考教招、医药生科与综合职能。每一项能力坐标均由真实作答、经历证据与独立新题复测交叉实证，证据不足诚实标记 UNKNOWN。',
                  'Built for Tech, Product, Consulting, Civil Service, Healthcare, and Corporate roles. Every competency score is grounded in independent rubric grading and fresh retests — never faking 0 for UNKNOWN.',
                )}
              </p>
            </div>

            <div className="cp-auth-instrument-card cp-spotlight-card" {...spotlight}>
              <div className="cp-auth-instrument-head">
                <span className="cp-auth-live-title">
                  <span className="cp-auth-live-dot" aria-hidden="true" />
                  {text('诚实证据校准闭环 · 岗位独立基准', 'Honest Evidence Loop · Role-Scoped Baseline')}
                </span>
                <span className="cp-auth-unknown-pill">UNKNOWN ≠ 0</span>
              </div>

              <div className="cp-auth-instrument-body">
                <div className="cp-auth-gauge-well">
                  <EvidenceGauge
                    domains={PREVIEW_DOMAINS}
                    size={136}
                    subtitle={text('有独立证据', 'evidenced')}
                    unknownLabel={text('2 域 UNKNOWN', '2 UNKNOWN')}
                    showLegend
                    legendLabels={{
                      pass: text('达标', 'Pass'),
                      partial: text('部分', 'Partial'),
                      gap: text('待补', 'Gap'),
                      unknown: text('未知', 'Unknown'),
                    }}
                  />
                  <span className="cp-auth-gauge-caption">
                    {text('6 能力域实证进度', '6-domain evidence progress')}
                  </span>
                </div>

                <div className="cp-auth-loop-list">
                  <div className="cp-auth-loop-row">
                    <span className="cp-auth-loop-num">01</span>
                    <div className="cp-auth-loop-copy">
                      <strong>{text('真实作答诊断', 'Real-Answer Diagnosis')}</strong>
                      <span>
                        {text('6 题型实时组卷 · 逐条 Rubric 证据评分', '6 live formats · item-by-item rubric evidence')}
                      </span>
                    </div>
                    <span className="cp-auth-loop-tag is-score">{text('独立评分', 'Scored')}</span>
                  </div>
                  <div className="cp-auth-loop-row">
                    <span className="cp-auth-loop-num">02</span>
                    <div className="cp-auth-loop-copy">
                      <strong>{text('按失分项精学', 'Targeted Gap Study')}</strong>
                      <span>
                        {text('11 类 Agentic 视觉教学卡 · 交互实验舱', '11 Agentic visual teaching tools & live labs')}
                      </span>
                    </div>
                    <span className="cp-auth-loop-tag is-partial">{text('靶向补齐', 'Focused')}</span>
                  </div>
                  <div className="cp-auth-loop-row">
                    <span className="cp-auth-loop-num">03</span>
                    <div className="cp-auth-loop-copy">
                      <strong>{text('同域新题复测', 'Fresh Domain Retest')}</strong>
                      <span>
                        {text('独立新题验证原失分项 · 刷新真实能力坐标', 'Verify mastery with unseen questions')}
                      </span>
                    </div>
                    <span className="cp-auth-loop-tag is-pass">{text('实证闭环', 'Verified')}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <ul className="cp-auth-trust-footer">
            <li>{text('本地证据可追溯', 'Traceable local evidence')}</li>
            <li>{text('中英双语零 CDN', 'Bilingual · zero CDN')}</li>
            <li>{text('scrypt + HttpOnly 安全会话', 'scrypt + HttpOnly sessions')}</li>
            <li>{text('开源自托管', 'Self-hosted ready')}</li>
          </ul>
        </section>

        {/* Right 44% Floating Liquid Glass Panel */}
        <main className="cp-auth-panel">
          <div className="cp-auth-topbar">
            <div className="cp-auth-mobile-brand">
              <BrandEmblem size={28} />
              <span>InterviewBuddy</span>
            </div>

            <div className="cp-auth-util-group">
              <button
                type="button"
                className="cp-auth-util-btn"
                onClick={() => setLocale(english ? 'zh-CN' : 'en')}
                aria-label={text('切换界面语言', 'Switch display language')}
              >
                <Icon name="globe" size={14} />
                <span>{english ? 'English' : '简体中文'}</span>
              </button>

              <div
                className="cp-auth-theme-pill"
                role="group"
                aria-label={text('主题模式', 'Theme mode')}
                data-active-index={dark ? '1' : '0'}
              >
                <span className="cp-auth-theme-thumb" aria-hidden="true" />
                <button
                  type="button"
                  className={!dark ? 'is-active' : ''}
                  aria-pressed={!dark}
                  aria-label={text('陶瓷浅色主题', 'Ceramic Light theme')}
                  onClick={() => setPreference('light')}
                >
                  <Icon name="sun" size={13} />
                  <span>{text('陶瓷浅', 'Light')}</span>
                </button>
                <button
                  type="button"
                  className={dark ? 'is-active' : ''}
                  aria-pressed={dark}
                  aria-label={text('曜石深色主题', 'Smoked Obsidian Dark theme')}
                  onClick={() => setPreference('dark')}
                >
                  <Icon name="moon" size={13} />
                  <span>{text('曜石深', 'Dark')}</span>
                </button>
              </div>
            </div>
          </div>

          <p className="cp-auth-mobile-tagline">
            {text('真实作答 · 诚实证据校准闭环', 'Real answers · Honest evidence calibration loop')}
          </p>

          {children}

          <p className="cp-auth-fineprint">
            {text(
              '受严格认证门禁保护 · 登录后可随时在工作台内切换 Demo 空间体验',
              'Protected by fail-closed authentication · Switch to Demo anytime inside your workspace',
            )}
          </p>
        </main>
      </div>
    </div>
  );
}
