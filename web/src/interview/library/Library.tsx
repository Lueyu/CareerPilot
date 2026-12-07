import { useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { authApi } from "../../api/auth";
import { getWorkspace, type ExamHistoryPage } from "../../api/client";
import type { PodcastLibrary } from "../../api/podcasts";
import { LiveWaveform } from "../kit/MotionFeedback";
import { useOnboarding } from "../onboarding/OnboardingContext";
import Questions from "./Questions";
import { History, Materials, Projects, type StudyNoteSummary } from "./Collections";
import InterviewNotes, {
  type AdmittedCurationPayload,
  type InterviewSet,
} from "./InterviewNotes";
import LongTermMemorySection, {
  isDurableMemory,
  resolveMemoryTier,
  type MemoryListPayload,
} from "./LongTermMemorySection";
import { ButtonLink, Icon, PageTitle, type Items, useRead } from "./ui";
import { duration, readyEpisodes } from "../../podcasts/library/model";

const sections = [
  {
    id: "memory",
    title: "长期记忆",
    description: "个人身份底线、求职目标、项目认知与学习偏好（支持直接编辑）",
    unit: "条记忆",
    Component: LongTermMemorySection,
  },
  {
    id: "projects",
    title: "经历与项目库",
    description: "贴链接扫描与本地简历/ZIP 零落盘解析",
    unit: "项经历",
    Component: Projects,
  },
  {
    id: "questions",
    title: "我的题库",
    description: "题目、标签、难度与收藏",
    unit: "题",
    Component: Questions,
  },
  {
    id: "notes",
    title: "面经素材库",
    description: "AI 自主入库真题、RL 过滤捞回与异步导入",
    unit: "条真题",
    Component: InterviewNotes,
  },
  {
    id: "materials",
    title: "学习资料与播客",
    description: "复习笔记、多格式参考资料库与通勤播客",
    unit: "份资料",
    Component: Materials,
  },
  {
    id: "history",
    title: "评测历史",
    description: "历次正式考试、模拟面试与评分报告",
    unit: "次",
    Component: History,
  },
] as const;

function LibraryHome() {
  const { state: obState } = useOnboarding();
  const [generatingPack, setGeneratingPack] = useState(false);
  const [packMsg, setPackMsg] = useState<string | null>(null);
  const memory = useRead<MemoryListPayload>("/memory");
  const projects = useRead<Items<{ id: number }>>("/projects");
  const bank = useRead<{ total: number }>("/bank?limit=1");
  const admitted = useRead<AdmittedCurationPayload>("/bank/curation/admitted");
  const sets = useRead<Items<InterviewSet>>("/bank/interview-sets");
  const materials = useRead<Items<StudyNoteSummary>>("/study/notes");
  const podcasts = useRead<PodcastLibrary>("/podcasts");
  const history = useRead<ExamHistoryPage>("/exams/history");

  const durableMemories = (memory.data?.items ?? []).filter(isDurableMemory);
  const coreMemoryCount = durableMemories.filter(
    (item) => resolveMemoryTier(item) === "core",
  ).length;
  const ready = readyEpisodes(podcasts.data?.episodes ?? []);

  const notesCount =
    admitted.data && !admitted.error
      ? (admitted.data.total ?? admitted.data.items.length) +
        (sets.data && !sets.error ? sets.data.items.length : 0)
      : sets.data && !sets.error
        ? sets.data.items.length
        : undefined;

  const materialsCount =
    materials.data && !materials.error && podcasts.data && !podcasts.error
      ? materials.data.items.length + ready.length
      : undefined;

  const counts: Record<string, number | undefined> = {
    memory: memory.data && !memory.error ? durableMemories.length : undefined,
    projects: projects.error ? undefined : projects.data?.items.length,
    questions: bank.error ? undefined : bank.data?.total,
    notes: notesCount,
    materials: materialsCount,
    history: history.error ? undefined : history.data?.total_count,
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
    if (id === "memory") {
      return coreMemoryCount > 0
        ? { label: `${coreMemoryCount} 条 Core 置顶`, tone: "pass" }
        : { label: "直接编辑", tone: "neutral" };
    }
    if (id === "projects") {
      return { label: "零落盘扫描", tone: "neutral" };
    }
    if (id === "questions" && counts.questions != null && counts.questions > 0) {
      return { label: "已审核题库", tone: "pass" };
    }
    if (id === "notes") {
      return { label: "AI 筛选 · RL", tone: "neutral" };
    }
    if (id === "materials") {
      if (resumed) {
        return { label: `${duration(resumed.position_seconds)} 待续听`, tone: "pass" };
      }
      if (podcasts.data && !podcasts.error && ready.length > 0) {
        return { label: `${ready.length} 集播客`, tone: "neutral" };
      }
      return { label: "笔记 + 播客", tone: "neutral" };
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
        setPackMsg(
          `已按「${obState?.workspace.target_role || "当前岗位"}」生成并入库 ${res.generated_count} 道专属母题。`,
        );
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
        intro="六大独立知识与资产模块：长期记忆、零落盘项目库、题库、AI 自主筛选面经、学习资料与播客、评测历史。"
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
          导入面经
        </ButtonLink>
      </PageTitle>
      {packMsg && (
        <p className="ial-inset" role="status">
          {packMsg}
        </p>
      )}
      <div className="ial-library-grid cp-lib-grid-6" data-testid="library-orthogonal-grid">
        {sections.map(({ id, title, description, unit }) => {
          const badge = badgeFor(id);
          return (
            <Link
              key={id}
              to={`/library/${id}`}
              data-testid={`library-card-${id}`}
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
  if (section === "podcasts") {
    return (
      <div className="ial-page" key={getWorkspace() + ":podcasts"}>
        <Link className="ial-back" to="/library">
          返回资料库 <Icon name="chevron" />
        </Link>
        <Materials initialTab="podcasts" />
      </div>
    );
  }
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
