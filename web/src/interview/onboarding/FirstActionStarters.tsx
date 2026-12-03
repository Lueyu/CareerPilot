import { useNavigate } from 'react-router-dom';
import { useLocale } from '../../i18n';
import { Icon } from '../kit/Icon';
import { useSpotlightHover } from '../kit/tactileFeedback';

interface FirstActionStartersProps {
  onStartLiveExam: () => void;
  onStartMock: () => void;
}

export default function FirstActionStarters({
  onStartLiveExam,
  onStartMock,
}: FirstActionStartersProps) {
  const english = useLocale() === 'en';
  const text = (zh: string, en: string) => (english ? en : zh);
  const navigate = useNavigate();
  const spotlight = useSpotlightHover();

  return (
    <div className="cp-starters-grid" data-testid="cp-first-action-starters">
      <button type="button" className="cp-starter-card cp-spotlight-card" onClick={onStartLiveExam} {...spotlight}>
        <div className="cp-starter-top">
          <span className="cp-starter-icon">
            <Icon name="target" size={16} />
          </span>
          <span className="cp-starter-badge">{text('推荐首动 · 3 分钟', 'Quick start · 3 min')}</span>
        </div>
        <strong>{text('1 题快速摸底诊断', '1-Question Baseline Drill')}</strong>
        <p>
          {text(
            '先答 1 道目标职级核心题或发起 AI 实时出卷，立即建立你的首个实证能力坐标。',
            'Answer a single calibrated question or launch a live exam to record your first evidence point.',
          )}
        </p>
        <span className="cp-starter-cta">{text('立即开始 →', 'Start now →')}</span>
      </button>

      <button type="button" className="cp-starter-card cp-spotlight-card" onClick={onStartMock} {...spotlight}>
        <div className="cp-starter-top">
          <span className="cp-starter-icon">
            <Icon name="sparkles" size={16} />
          </span>
          <span className="cp-starter-badge">{text('真实追问', 'Live follow-up')}</span>
        </div>
        <strong>{text('定制一场 AI 模拟面试', 'Custom AI Mock Interview')}</strong>
        <p>
          {text(
            '按真实一面节奏逐轮追问，可随时调节面试官压力旋钮与打断开关。',
            'Multi-round structured mock interview with tactile pressure knob & follow-up depth.',
          )}
        </p>
        <span className="cp-starter-cta">{text('开启模拟 →', 'Start mock →')}</span>
      </button>

      <button type="button" className="cp-starter-card cp-spotlight-card" onClick={() => navigate('/library/notes?review=1')} {...spotlight}>
        <div className="cp-starter-top">
          <span className="cp-starter-icon">
            <Icon name="folder" size={16} />
          </span>
          <span className="cp-starter-badge">{text('个人资料库', 'Personal Library')}</span>
        </div>
        <strong>{text('导入经历、JD 或面经建库', 'Import Resume, JD or Notes')}</strong>
        <p>
          {text(
            '上传简历、目标岗位 JD、面经真题或业务案例（研发岗亦可选配仓库扫描），生成专属深挖题库。',
            'Upload resumes, target JDs, interview transcripts, or STAR cases to build a grounded private bank.',
          )}
        </p>
        <span className="cp-starter-cta">{text('前往资料库 →', 'Open Library →')}</span>
      </button>
    </div>
  );
}
