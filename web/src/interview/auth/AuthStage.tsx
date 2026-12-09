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
          </div>

          <div className="cp-auth-hero-stack">
            <div className="cp-auth-hero-copy">
              <h1>
                {text('真正懂你背景的', 'A personal interviewer')}
                <br />
                {text('个性化面试官。', 'who knows your background.')}
              </h1>
              <p className="cp-auth-hero-tagline">
                {text(
                  '按经历追问 · 失分精学 · 新题实证',
                  'Tailored to your projects · Targeted study · Verified retests',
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
                  <span>{text('浅色', 'Light')}</span>
                </button>
                <button
                  type="button"
                  className={dark ? 'is-active' : ''}
                  aria-pressed={dark}
                  aria-label={text('曜石深色主题', 'Smoked Obsidian Dark theme')}
                  onClick={() => setPreference('dark')}
                >
                  <Icon name="moon" size={13} />
                  <span>{text('深色', 'Dark')}</span>
                </button>
              </div>
            </div>
          </div>

          <p className="cp-auth-mobile-tagline">
            {text('真正懂你背景的个性化面试官 · 按经历追问 · 新题实证', 'Your personal interviewer · Tailored drills · Verified proof')}
          </p>

          {children}
        </main>
      </div>

      <footer className="cp-auth-icp-footer">
        <a
          className="cp-auth-icp-link"
          href="https://beian.miit.gov.cn/"
          target="_blank"
          rel="noopener noreferrer"
        >
          沪ICP备2026066742号-1
        </a>
      </footer>
    </div>
  );
}
