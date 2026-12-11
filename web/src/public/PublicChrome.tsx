import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { switchLocalWorkspace } from '../api/localTransport';
import { setLocale, useLocale } from '../i18n';
import {
  ArrowUpRightIcon,
  CheckIcon,
  CopyIcon,
  EditorialBrandMark,
  MenuIcon,
  MoonIcon,
  SearchIcon,
  SunIcon,
} from './EditorialArtwork';
import {
  applyEditorialThemeToDom,
  hasStoredAuthSession,
  resolveServerOrigin,
  useEditorialTheme,
  usePersistedOsTab,
} from './editorialTheme';

export function enterReadonlyDemo(navigate: (to: string) => void): void {
  try {
    switchLocalWorkspace('demo');
  } catch {
    /* ignore storage failures */
  }
  navigate('/chat?demo=1');
}

export function enterFeynmanWorkspace(navigate: (to: string) => void): void {
  if (hasStoredAuthSession()) {
    navigate('/chat');
  } else {
    navigate('/login');
  }
}

export function OsCommandTerminal({
  powershell,
  posix,
  title,
  testIdPrefix = 'ib-os-cmd',
}: {
  powershell: string;
  posix: string;
  title?: string;
  testIdPrefix?: string;
}) {
  const english = useLocale() === 'en';
  const [osTab, setOsTab] = usePersistedOsTab();
  const [copied, setCopied] = useState(false);
  const [lastCopiedText, setLastCopiedText] = useState('');

  const origin = resolveServerOrigin();
  const resolvedPs = powershell.replace(/\{ORIGIN\}/g, origin);
  const resolvedPosix = posix.replace(/\{ORIGIN\}/g, origin);
  const activeCommand = osTab === 'powershell' ? resolvedPs : resolvedPosix;

  const handleCopy = async () => {
    setLastCopiedText(activeCommand);
    setCopied(true);
    try {
      await globalThis.navigator?.clipboard?.writeText?.(activeCommand);
    } catch {
      /* headless / non-HTTPS fallback still shows copied feedback */
    }
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div
      className="ib-os-terminal"
      data-testid={testIdPrefix}
      data-active-os={osTab}
      data-copied-text={lastCopiedText}
    >
      <div className="ib-os-terminal-bar">
        <div className="ib-os-tabs" role="tablist" aria-label={title || (english ? 'OS shell syntax' : '操作系统终端语法')}>
          <button
            type="button"
            role="tab"
            aria-selected={osTab === 'powershell'}
            data-testid={`${testIdPrefix}-tab-powershell`}
            className={`ib-os-tab-btn ${osTab === 'powershell' ? 'is-active' : ''}`}
            onClick={() => {
              setOsTab('powershell');
              setCopied(false);
            }}
          >
            Windows PowerShell 5.1 (;)
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={osTab === 'posix'}
            data-testid={`${testIdPrefix}-tab-posix`}
            className={`ib-os-tab-btn ${osTab === 'posix' ? 'is-active' : ''}`}
            onClick={() => {
              setOsTab('posix');
              setCopied(false);
            }}
          >
            macOS / Linux (&amp;&amp;)
          </button>
        </div>

        <button
          type="button"
          className="ib-os-copy-btn"
          data-testid={`${testIdPrefix}-copy`}
          onClick={() => void handleCopy()}
        >
          {copied ? <CheckIcon size={12} /> : <CopyIcon size={12} />}
          <span>{copied ? (english ? 'Copied' : '已复制') : english ? 'Copy' : '复制命令'}</span>
        </button>
      </div>
      <pre className="ib-os-terminal-pre" data-testid={`${testIdPrefix}-code`}>
        <code>{activeCommand}</code>
      </pre>
    </div>
  );
}

export function PublicNavbar({
  activeSection = 'landing',
  onOpenDocSearch,
}: {
  activeSection?: 'landing' | 'docs';
  onOpenDocSearch?: () => void;
}) {
  const locale = useLocale();
  const english = locale === 'en';
  const [theme, setTheme] = useEditorialTheme();
  const [mobileOpen, setMobileOpen] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    applyEditorialThemeToDom(theme);
  }, [theme]);

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname, location.hash]);

  const text = (zh: string, en: string) => (english ? en : zh);
  const isLanding = location.pathname === '/' || location.pathname === '/welcome';
  const anchorHref = (hash: string) => (isLanding ? hash : `/welcome${hash}`);

  return (
    <header className="ib-ed-navbar" data-testid="ib-public-navbar">
      <div className="ib-ed-navbar-inner">
        <Link to={hasStoredAuthSession() ? '/welcome' : '/'} className="ib-ed-brand-link ib-pub-brand">
          <EditorialBrandMark size={27} />
          <span className="ib-ed-brand-text">
            <span className="ib-ed-brand-title">InterviewBuddy</span>
            <span className="ib-ed-brand-sub">EDGE-CLOUD FEYNMAN v3</span>
          </span>
        </Link>

        <nav className="ib-ed-nav-links" aria-label={text('产品主导航', 'Primary navigation')}>
          <a href={anchorHref('#architecture')} className="ib-ed-nav-link">
            {text('功能架构', 'Architecture')}
          </a>
          <a href={anchorHref('#bento')} className="ib-ed-nav-link">
            {text('活体沙盒', 'Live Sandboxes')}
          </a>
          <a href={anchorHref('#plugins')} className="ib-ed-nav-link">
            {text('三层插件', '3-Tier Plugins')}
          </a>
          <Link
            to="/docs"
            className={`ib-ed-nav-link ${activeSection === 'docs' ? 'is-active' : ''}`}
          >
            {text('文档中心 /docs', 'Docs /docs')}
          </Link>
          <a
            href="https://agent-interview.icu/"
            target="_blank"
            rel="noopener noreferrer"
            className="ib-ed-nav-link"
          >
            <span>{text('公开题库研习社', 'Question Commons')}</span>
            <ArrowUpRightIcon size={11} />
          </a>
        </nav>

        <div className="ib-ed-nav-actions">
          {onOpenDocSearch && (
            <button
              type="button"
              className="ib-ed-locale-btn ib-ed-nav-search-btn"
              data-testid="ib-docs-search-trigger"
              onClick={onOpenDocSearch}
              aria-label={text('搜索文档 (Ctrl+K)', 'Search docs (Ctrl+K)')}
            >
              <SearchIcon size={13} />
              <span className="ib-ed-hide-mobile">{text('检索文档', 'Search')}</span>
              <span className="ib-ed-hide-mobile">Ctrl+K</span>
            </button>
          )}

          <div
            className="ib-ed-theme-switch"
            role="group"
            aria-label={text('宣纸与松烟主题切换', 'Xuan-Paper Day & Pine-Soot Night theme switch')}
          >
            <button
              type="button"
              data-testid="ib-theme-day"
              aria-pressed={theme === 'day'}
              className={`ib-ed-theme-btn ${theme === 'day' ? 'is-active' : ''}`}
              onClick={() => setTheme('day')}
            >
              <SunIcon size={12} />
              <span>{text('宣纸', 'Paper')}</span>
            </button>
            <button
              type="button"
              data-testid="ib-theme-night"
              aria-pressed={theme === 'night'}
              className={`ib-ed-theme-btn ${theme === 'night' ? 'is-active' : ''}`}
              onClick={() => setTheme('night')}
            >
              <MoonIcon size={12} />
              <span>{text('松烟', 'Soot')}</span>
            </button>
          </div>

          <button
            type="button"
            data-testid="ib-locale-toggle"
            className="ib-ed-locale-btn ib-ed-nav-locale-inline"
            onClick={() => setLocale(english ? 'zh-CN' : 'en')}
            aria-label={text('切换至英文 English', 'Switch to Simplified Chinese 简体中文')}
          >
            {english ? '简体中文' : 'EN / 中'}
          </button>

          <button
            type="button"
            data-testid="ib-nav-demo-btn"
            className="ib-ed-btn-ghost ib-ed-nav-demo-inline"
            onClick={() => enterReadonlyDemo(navigate)}
          >
            {text('只读 Demo', 'Live Demo')}
          </button>

          <button
            type="button"
            data-testid="ib-nav-workspace-btn"
            className="ib-ed-btn-primary ib-ed-nav-workspace-inline"
            onClick={() => enterFeynmanWorkspace(navigate)}
          >
            <span>{text('进入费曼工作台', 'Open Workspace')}</span>
            <span aria-hidden="true">→</span>
          </button>

          <button
            type="button"
            className="ib-ed-mobile-menu-btn"
            data-testid="ib-mobile-menu-btn"
            aria-label={text('展开导航菜单', 'Toggle navigation menu')}
            aria-expanded={mobileOpen}
            onClick={() => setMobileOpen((v) => !v)}
          >
            <MenuIcon size={16} />
          </button>
        </div>
      </div>

      <div className={`ib-ed-mobile-drawer ${mobileOpen ? 'is-open' : ''}`}>
        <div className="ib-ed-mobile-drawer-links">
          <a href={anchorHref('#architecture')} className="ib-ed-nav-link">
            {text('功能架构', 'Architecture')}
          </a>
          <a href={anchorHref('#bento')} className="ib-ed-nav-link">
            {text('活体沙盒', 'Live Sandboxes')}
          </a>
          <a href={anchorHref('#plugins')} className="ib-ed-nav-link">
            {text('三层插件', '3-Tier Plugins')}
          </a>
          <Link to="/docs" className="ib-ed-nav-link">
            {text('文档中心 /docs', 'Docs /docs')}
          </Link>
          <a
            href="https://agent-interview.icu/"
            target="_blank"
            rel="noopener noreferrer"
            className="ib-ed-nav-link"
          >
            {text('公开题库研习社 ↗', 'Question Commons ↗')}
          </a>
        </div>
        <div className="ib-ed-mobile-drawer-actions">
          <button
            type="button"
            data-testid="ib-mobile-drawer-workspace-btn"
            className="ib-ed-btn-primary"
            onClick={() => enterFeynmanWorkspace(navigate)}
          >
            <span>{text('进入费曼工作台', 'Open Workspace')}</span>
            <span aria-hidden="true">→</span>
          </button>
          <button
            type="button"
            className="ib-ed-btn-ghost"
            onClick={() => enterReadonlyDemo(navigate)}
          >
            {text('免登录只读 Demo', 'Read-Only Demo')}
          </button>
          <button
            type="button"
            data-testid="ib-mobile-drawer-locale-btn"
            className="ib-ed-locale-btn"
            onClick={() => setLocale(english ? 'zh-CN' : 'en')}
          >
            {english ? '切换：简体中文' : 'Language: English'}
          </button>
          <Link to="/login" className="ib-ed-btn-ghost">
            {text('登录 / 注册账号', 'Sign In / Register')}
          </Link>
        </div>
      </div>
    </header>
  );
}
