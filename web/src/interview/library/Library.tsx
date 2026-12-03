import { useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { authApi } from "../../api/auth";
import { getWorkspace, type ExamHistoryPage } from "../../api/client";
import type { PodcastLibrary } from "../../api/podcasts";
import { LiveWaveform } from "../kit/MotionFeedback";
import { useOnboarding } from "../onboarding/OnboardingContext";
import Questions from "./Questions";
import { History, Materials, Projects, type StudyNoteSummary } from "./Collections";
import InterviewNotes, { type PendingImports, type InterviewSet } from "./InterviewNotes";
import Podcasts from "./Podcasts";
import { ButtonLink, Icon, PageTitle, type Items, useRead } from "./ui";
import { duration, readyEpisodes } from "../../podcasts/library/model";

const sections = [
  {
    id: "questions",
    title: "我的题库",
    description: "题目、标签、难度和收藏",
    unit: "题",
    Component: Questions,
  },
  {
    id: "projects",
    title: "经历与项目库",
    description: "简历经历、STAR 业务案例、作品集与可选代码仓",
    unit: "项经历",
    Component: Projects,
  },
  {
    id: "notes",
    title: "面经素材库",
    description: "导入面经、审核候选题和查看面试题集",
    unit: "条可见记录",
    Component: InterviewNotes,
  },
  {
    id: "history",
    title: "历史记录",
    description: "历次考试、模拟和评分报告",
    unit: "次",
    Component: History,
  },
  {
    id: "materials",
    title: "学习资料",
    description: "复习笔记和通勤播客",
    unit: "份笔记",
    Component: Materials,
  },
  {
    id: "podcasts",
    title: "通勤播客",
    description: "题库讲解与播放记录",
    unit: "集",
    Component: Podcasts,
  },
] as const;

function LibraryHome() {
  const { state: obState } = useOnboarding();
  const [generatingPack, setGeneratingPack] = useState(false);
  const [packMsg, setPackMsg] = useState<string | null>(null);
  const bank = useRead<{ total: number }>("/bank?limit=1");
  const projects = useRead<Items<{ id: number }>>("/projects");
  const pending = useRead<PendingImports>("/bank/imports/pending");
  const sets = useRead<Items<InterviewSet>>("/bank/interview-sets");
  const history = useRead<ExamHistoryPage>("/exams/history");
  const materials = useRead<Items<StudyNoteSummary>>("/study/notes");
  const podcasts = useRead<PodcastLibrary>("/podcasts");
  const ready = readyEpisodes(podcasts.data?.episodes ?? []);
  const pendingDraftCount = (pending.data?.imports ?? []).reduce(
    (sum, batch) => sum + batch.items.filter((item) => item.status === "DRAFT").length,
    0,
  );
  const counts: Record<string, number | undefined> = {
    questions: bank.error ? undefined : bank.data?.total,
    projects: projects.error ? undefined : projects.data?.items.length,
    notes:
      pending.data && sets.data && !pending.error && !sets.error
        ? pending.data.imports.length + sets.data.items.length
        : undefined,
    history: history.error ? undefined : history.data?.total_count,
    materials: materials.error ? undefined : materials.data?.items.length,
    podcasts: podcasts.data && !podcasts.error ? ready.length : undefined,
  };
  const resumed = ready.find(
    (episode) =>
      episode.position_seconds > 0 && episode.position_seconds < episode.duration_seconds,
  );
  const episode = resumed ?? ready[0];
  const episodeProgress =
    episode && episode.duration_seconds > 0
      ? Math.min(1, Math.max(0, episode.position_seconds / episode.duration_seconds))
      : 0;

  const badgeFor = (id: string): { label: string; tone: "pass" | "partial" | "neutral" } | null => {
    if (id === "notes" && pendingDraftCount > 0) {
      return { label: `${pendingDraftCount} 题待审草稿`, tone: "partial" };
    }
    if (id === "questions" && counts.questions != null && counts.questions > 0) {
      return { label: "已审核题库", tone: "pass" };
    }
    if (id === "materials") {
      return { label: "Markdown / KaTeX", tone: "neutral" };
    }
    if (id === "podcasts" && resumed) {
      return { label: `${duration(resumed.position_seconds)} 待续听`, tone: "pass" };
    }
    return null;
  };

  async function handleExpandStarterPack() {
    setGeneratingPack(true);
    setPackMsg(null);
    try {
      const res = await authApi.generateStarterPack({ count: 6, force: true });
      if (res.status === "llm_unconfigured") {
        setPackMsg(res.message || "请先在设置中配置当前工作区可用的大模型连接。");
      } else {
        setPackMsg(`已按「${obState?.workspace.target_role || "当前岗位"}」生成并入库 ${res.generated_count} 道专属母题。`);
        bank.reload();
      }
    } catch (err) {
      setPackMsg(err instanceof Error ? err.message : "生成母题包失败，请稍后重试。");
    } finally {
      setGeneratingPack(false);
    }
  }

  return (
    <>
      <PageTitle
        title="资料库"
        intro="管理岗位专属题库、简历经历/STAR 案例、面经真题、考试记录与学习资料；任一条目均可一键带入聊天开练。"
      >
        <button
          type="button"
          className="ial-button"
          disabled={generatingPack}
          onClick={() => void handleExpandStarterPack()}
        >
          {generatingPack ? "正在生成专属母题…" : "AI 生成岗位母题包"}
        </button>
        <ButtonLink to="/library/notes?import=1" primary>
          <Icon name="paperclip" />
          导入面经 / 简历
        </ButtonLink>
      </PageTitle>
      {packMsg && (
        <p className="ial-inset" role="status">
          {packMsg}
        </p>
      )}
      <div className="ial-library-grid cp-lib-grid-6">
        {sections.map(({ id, title, description, unit }) => {
          const badge = badgeFor(id);
          return (
            <Link
              key={id}
              to={`/library/${id}`}
              className={`ial-panel ial-destination ial-destination-${id}`}
            >
              <span className="ial-destination-top">
                <Icon name={id} tile />
                {badge ? (
                  <span className={`cp-lib-badge cp-lib-badge-${badge.tone} cp-tabular`}>
                    {badge.label}
                  </span>
                ) : (
                  <Icon name="arrow" />
                )}
              </span>
              <h2>{title}</h2>
              <p>{description}</p>
              <span className="ial-count">
                <strong className="cp-tabular">{counts[id] ?? "—"}</strong>
                <small>{counts[id] == null ? "数量暂不可用" : unit}</small>
              </span>
            </Link>
          );
        })}
      </div>
      <section className="ial-panel ial-library-podcast cp-lib-podcast-bar">
        <header>
          <h2>
            <Icon name="podcasts" tile />
            继续通勤播客
          </h2>
          <small className="cp-tabular">
            {resumed ? "上次听到 " + duration(resumed.position_seconds) : ""}
          </small>
        </header>
        {episode && !podcasts.error ? (
          <div className="ial-podcast-home-row cp-lib-podcast-row">
            <div className="cp-lib-wave-wrap">
              <LiveWaveform
                playing={false}
                bars={18}
                progress={episodeProgress}
                ariaLabel={`${episode.title} 播放进度`}
              />
            </div>
            <div>
              <strong>{episode.title}</strong>
              <small className="cp-tabular">
                {[episode.topic, duration(episode.duration_seconds)].filter(Boolean).join(" · ")}
              </small>
            </div>
            <ButtonLink to={`/library/podcasts?episode=${episode.id}`} primary>
              {resumed ? "继续听" : "播放这集"}
            </ButtonLink>
          </div>
        ) : (
          <div className="ial-toolbar">
            <small>
              {podcasts.error
                ? "节目库暂不可用"
                : podcasts.loading
                  ? "正在读取节目…"
                  : "暂无可播放节目"}
            </small>
            <ButtonLink to="/library/podcasts">打开播客库</ButtonLink>
          </div>
        )}
      </section>
    </>
  );
}

export default function Library() {
  const { section } = useParams();
  const selected = sections.find((item) => item.id === section);
  if (section && !selected) return <Navigate to="/library" replace />;
  return (
    <div className="ial-page" key={getWorkspace() + ":" + (section ?? "")}>
      {selected ? (
        <>
          <Link className="ial-back" to="/library">
            返回资料库 <Icon name="chevron" />
          </Link>
          <selected.Component />
        </>
      ) : (
        <LibraryHome />
      )}
    </div>
  );
}
