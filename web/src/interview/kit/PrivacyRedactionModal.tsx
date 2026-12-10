import { useEffect, useMemo, useState } from 'react';
import { ShieldAlert, Plus, Trash2, X } from 'lucide-react';
import { useLocale } from '../../i18n';
import {
  DEFAULT_NDA_RULE_PRESETS,
  applyRedactionRules,
  serializeRedactionMap,
  suggestNdaPatterns,
  type RedactionRule,
} from '../../lib/privacyRedactor';

export interface PrivacyRedactionConfirmPayload {
  rules: RedactionRule[];
  redactionMapJson: string;
  redactedText?: string;
}

export interface PrivacyRedactionModalProps {
  open: boolean;
  fileName: string;
  previewText?: string | null;
  isBinaryDeck?: boolean;
  initialRules?: RedactionRule[];
  onCancel: () => void;
  onConfirm: (payload: PrivacyRedactionConfirmPayload) => void;
}

function createEditableRules(initialRules?: RedactionRule[]): RedactionRule[] {
  if (initialRules && initialRules.length > 0) {
    return initialRules.map((r, idx) => ({
      id: r.id || `rule-${idx}`,
      find: r.find,
      replace: r.replace,
      caseSensitive: Boolean(r.caseSensitive),
    }));
  }
  return [{ id: 'rule-0', find: '', replace: '某头部消费品客户A' }];
}

export function PrivacyRedactionModal({
  open,
  fileName,
  previewText = null,
  isBinaryDeck = false,
  initialRules,
  onCancel,
  onConfirm,
}: PrivacyRedactionModalProps) {
  const english = useLocale() === 'en';
  const text = (zh: string, en: string) => (english ? en : zh);

  const [rules, setRules] = useState<RedactionRule[]>(() => createEditableRules(initialRules));

  useEffect(() => {
    if (!open) return;
    setRules(createEditableRules(initialRules));
  }, [open, fileName, initialRules]);

  const activeRules = useMemo(
    () => rules.filter((r) => r.find.trim().length > 0),
    [rules],
  );

  const previewResult = useMemo(() => {
    if (previewText == null) return null;
    return applyRedactionRules(previewText, activeRules);
  }, [previewText, activeRules]);

  const detectedSuggestions = useMemo(() => {
    if (!previewText) return [];
    const existing = new Set(rules.map((r) => r.find.trim().toLowerCase()).filter(Boolean));
    return suggestNdaPatterns(previewText).filter(
      (s) => !existing.has(s.find.trim().toLowerCase()),
    );
  }, [previewText, rules]);

  if (!open) return null;

  function updateRule(idx: number, patch: Partial<RedactionRule>) {
    setRules((prev) => prev.map((item, i) => (i === idx ? { ...item, ...patch } : item)));
  }

  function addRule(find = '', replace = 'XX') {
    setRules((prev) => {
      const hasOnlyBlank = prev.length === 1 && !prev[0].find.trim();
      const nextItem: RedactionRule = {
        id: `rule-${Date.now()}-${prev.length}`,
        find,
        replace,
      };
      return hasOnlyBlank && find ? [nextItem] : [...prev, nextItem];
    });
  }

  function removeRule(idx: number) {
    setRules((prev) => {
      const next = prev.filter((_, i) => i !== idx);
      return next.length > 0 ? next : [{ id: 'rule-0', find: '', replace: '客户A' }];
    });
  }

  function handleConfirm(skipRules = false) {
    const finalRules = skipRules ? [] : activeRules;
    const redactionMapJson = serializeRedactionMap(finalRules);
    const redactedText =
      previewText != null
        ? skipRules
          ? previewText
          : applyRedactionRules(previewText, finalRules).redactedText
        : undefined;
    onConfirm({
      rules: finalRules,
      redactionMapJson,
      redactedText,
    });
  }

  return (
    <div
      className="cp-dialog-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget) onCancel();
      }}
    >
      <section
        className="cp-dialog-panel cp-redaction-modal"
        role="dialog"
        aria-modal="true"
        aria-label={text('NDA 隐私脱敏替换', 'NDA Privacy Redaction')}
        data-testid="privacy-redaction-modal"
      >
        <header className="cp-dialog-header">
          <div className="cp-redaction-title-group">
            <ShieldAlert size={18} aria-hidden="true" />
            <div>
              <h2 className="cp-dialog-title">
                {text('上传前 NDA 隐私脱敏', 'Pre-Upload NDA Privacy Redaction')}
              </h2>
              <small className="cp-redaction-filename">{fileName}</small>
            </div>
          </div>
          <button
            type="button"
            className="cp-dialog-close"
            onClick={onCancel}
            aria-label={text('关闭脱敏弹窗', 'Close redaction dialog')}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </header>

        <div className="cp-redaction-threat-banner">
          {isBinaryDeck
            ? text(
                '二进制 PPTX/PDF 保护：规则映射表将随内存流发送，服务端在送入大模型与向量索引前于内存完成正文、表格与演讲者备注替换，原文件用后即焚。',
                'Binary PPTX/PDF protection: replacement pairs are applied in RAM across slides, tables, and speaker notes before any LLM call or indexing; raw bytes are zeroed.',
              )
            : text(
                '纯文本前置保护：敏感词将在浏览器本地直接完成替换，未脱敏文本不会离开您的设备。',
                'Client-side protection: sensitive terms are replaced directly in the browser before upload.',
              )}
        </div>

        <div className="cp-redaction-presets">
          <span className="cp-redaction-section-label">
            {text('常用 NDA 替换模板（点击填入）：', 'Quick NDA presets:')}
          </span>
          <div className="cp-redaction-chip-row">
            {DEFAULT_NDA_RULE_PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                className="cp-redaction-chip"
                onClick={() => addRule(preset.find, preset.replace)}
              >
                {text(preset.labelZh, preset.labelEn)}
              </button>
            ))}
            {detectedSuggestions.map((s) => (
              <button
                key={s.find}
                type="button"
                className="cp-redaction-chip is-detected"
                onClick={() => addRule(s.find, s.replace)}
              >
                {text(`识别：${s.find} → ${s.replace}`, `Detected: ${s.find} → ${s.replace}`)}
              </button>
            ))}
          </div>
        </div>

        <div className="cp-redaction-rules">
          <div className="cp-redaction-rules-head">
            <span className="cp-redaction-section-label">
              {text('自定义敏感词替换对', 'Custom Find & Replace Rules')}
            </span>
            <button
              type="button"
              className="ial-button"
              data-testid="privacy-add-rule-btn"
              onClick={() => addRule('', '客户B')}
            >
              <Plus size={14} aria-hidden="true" />
              <span>{text('添加规则', 'Add rule')}</span>
            </button>
          </div>

          <div className="cp-redaction-rule-list">
            {rules.map((rule, idx) => {
              const matchInfo = previewResult?.matches.find(
                (m) => m.find.toLowerCase() === rule.find.trim().toLowerCase(),
              );
              return (
                <div key={rule.id || idx} className="cp-redaction-rule-row">
                  <input
                    type="text"
                    className="cp-auth-input"
                    data-testid={`privacy-rule-find-${idx}`}
                    aria-label={text(`敏感词 ${idx + 1}`, `Sensitive term ${idx + 1}`)}
                    placeholder={text('真实客户名 / 金额 / 标的名', 'Real client name / figure / target')}
                    value={rule.find}
                    onChange={(e) => updateRule(idx, { find: e.target.value })}
                  />
                  <span className="cp-redaction-arrow" aria-hidden="true">→</span>
                  <input
                    type="text"
                    className="cp-auth-input"
                    data-testid={`privacy-rule-replace-${idx}`}
                    aria-label={text(`替换为 ${idx + 1}`, `Replace with ${idx + 1}`)}
                    placeholder={text('脱敏占位（如：客户A / XX亿）', 'Redacted alias (e.g. Client A)')}
                    value={rule.replace}
                    onChange={(e) => updateRule(idx, { replace: e.target.value })}
                  />
                  {previewResult && rule.find.trim() ? (
                    <span className="cp-redaction-match-pill">
                      {matchInfo ? `${matchInfo.count}` : '0'}
                    </span>
                  ) : null}
                  <button
                    type="button"
                    className="cp-dialog-close"
                    aria-label={text(`删除规则 ${idx + 1}`, `Remove rule ${idx + 1}`)}
                    onClick={() => removeRule(idx)}
                  >
                    <Trash2 size={14} aria-hidden="true" />
                  </button>
                </div>
              );
            })}
          </div>
        </div>

        {previewResult && (
          <div className="cp-redaction-preview-box" data-testid="privacy-redaction-preview">
            <div className="cp-redaction-preview-head">
              <strong>{text('脱敏预览', 'Redacted Preview')}</strong>
              <span className="cp-redaction-match-pill">
                {text(
                  `已匹配 ${previewResult.totalReplacements} 处敏感词`,
                  `${previewResult.totalReplacements} match(es) replaced`,
                )}
              </span>
            </div>
            <pre className="cp-redaction-preview-pre">
              {previewResult.redactedText.slice(0, 1200)}
            </pre>
          </div>
        )}

        <footer className="cp-dialog-actions cp-redaction-actions">
          <button
            type="button"
            className="ial-button"
            data-testid="privacy-redaction-cancel"
            onClick={onCancel}
          >
            {text('取消', 'Cancel')}
          </button>
          <button
            type="button"
            className="ial-button"
            data-testid="privacy-redaction-skip"
            onClick={() => handleConfirm(true)}
          >
            {text('无需脱敏直接上传', 'Upload without redaction')}
          </button>
          <button
            type="button"
            className="ial-button ial-primary"
            data-testid="privacy-redaction-confirm"
            onClick={() => handleConfirm(false)}
          >
            {text('确认脱敏并继续', 'Apply Redaction & Upload')}
          </button>
        </footer>
      </section>
    </div>
  );
}

export default PrivacyRedactionModal;
