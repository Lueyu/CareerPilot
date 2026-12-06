import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  Link,
  useLocation,
  useNavigate,
  useNavigationType,
  useParams,
  useSearchParams,
} from "react-router-dom";
import {
  api,
  getWorkspace,
  normalizeError,
  workspaceStorageKey,
  type BackgroundTaskItem,
} from "../../api/client";
import StudyMarkdown from "../../components/StudyMarkdown";
import { useWorkspaceSession } from "../../components/WorkspaceLogin";
import { TeachingLayoutComposer } from "../teaching/TeachingLayoutComposer";
import { useLocale, useT } from "../../i18n";
import { useScrollbarGutter } from "../../lib/useScrollbarGutter";
import { ErrorNotice, type ErrorLike } from "../kit/ErrorNotice";
import { Icon as KitIcon } from "../kit/Icon";
import { AIThinkingOrb } from "../kit/MotionFeedback";
import { InlineExamTaskCard } from "../tasks/InlineExamTaskCard";
import { useTaskCenter } from "../tasks/TaskCenterContext";
import FirstActionStarters from "../onboarding/FirstActionStarters";
import Composer, { type ComposerMode } from "./Composer";
import ContextInspector, { type InspectorTab } from "./ContextInspector";
import {
  BenchmarkCard,
  HistoryCard,
  LibraryInventoryCard,
  PlanCard,
  ProjectCard,
  QuestionSearchCard,
  ReportCard,
} from "./DataCards";
import { JdCard, MaterialCard, SaveNote } from "./MaterialCards";
import { MemoryWritePill } from "./MemoryWritePill";
import { SessionInterviewChecklistBar } from "./SessionInterviewChecklistBar";
import { InChatBankCommitCard } from "./InChatBankCommitCard";
import { mockInterviewProgress } from "./mockInterview";
import MockInterviewGuide from "./MockInterviewGuide";
import {
  chatUrl,
  errorText,
  examConfigUrl,
  examTopic,
  materialText,
  parsePrompt,
  positiveId,
  requestedWorkflow,
  roles,
  workflowCommand,
  workflows,
  type ActiveExamFocus,
  type ExamReviewMode,
  type ImportStagingItem,
  type ImportStagingState,
  type Intent,
  type InterviewerPressure,
  type Message,
  type MockPurpose,
  type Role,
  type Session,
  type Workflow,
  type WorkflowOperation,
  type WorkflowRun,
} from "./model";
import { Flashcards, PracticeCard } from "./PracticeCards";
import { ConditionalWorkflowBanner } from "./ConditionalWorkflowBanner";
import { MessageFeedbackBar } from "./MessageFeedbackBar";
import { ToolProposalCard } from "./ToolProposalCard";
import { ExamReviewPane, type ExamReviewAskPayload } from "../exam/ExamReviewPane";
import { HoldToTalkButton } from "../voice/HoldToTalkButton";
import {
  trackReportChatBounce,
  trackReportQuestionAsk,
  trackUnlinkedExamReview,
} from "../uxTelemetry";
import { track } from "../../telemetry";
import { Card } from "./ui";
import { notifyHistory, sessionPath, sessionsPath, useConversation } from "./useConversation";
import "./chat.css";

type ExamConfig = (options: {
  sessionId?: number;
  topic?: string;
  onDismiss?: () => void;
  onLiveExamStarted?: (task: BackgroundTaskItem) => void;
}) => ReactNode;
type Props = { renderExamConfig?: ExamConfig };
type Panel = { intent: Intent | "project"; topic?: string; focus?: number };
type Question = { id: number; title: string };

const roleActions: Record<Role, Panel["intent"]> = {
  interviewer: "practice",
  exam: "exam",
  coach: "plan",
  analyst: "benchmark",
  resume: "project",
  collect: "import",
};

const enMockStageNames = [
  "Preparation",
  "Introduction",
  "Technical",
  "System design",
  "Behavioral",
  "Review",
];

function restore(key: string) {
  try {
    return localStorage.getItem(key) ?? "";
  } catch {
    return "";
  }
}

function remember(key: string, value: string) {
  try {
    if (value) localStorage.setItem(key, value);
    else localStorage.removeItem(key);
  } catch {
    /* Private windows may prevent storage. */
  }
}

function readPressure(key: string): InterviewerPressure {
  const saved = restore(key);
  if (saved === "gentle" || saved === "realistic" || saved === "stress") return saved;
  return "realistic";
}

function formatTrustDuration(ms?: number): string | null {
  if (typeof ms !== "number" || !Number.isFinite(ms) || ms < 0) return null;
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

function studyAction(role: Role, content: string, questionId?: number) {
  if (questionId) return "critique";
  if (role === "interviewer") return "interview";
  if (role === "resume" && /\bJD\b|岗位|职位/i.test(content)) return "jd";
  if (role === "resume") return "project";
  return "explain";
}

function AnswerQuestion({
  question,
  submit,
  disabled,
}: {
  question: Question;
  submit: (answer: string) => Promise<boolean>;
  disabled: boolean;
}) {
  const t = useT();
  const [answer, setAnswer] = useState("");
  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!answer.trim() || disabled) return;
    if (await submit(answer.trim())) setAnswer("");
  }
  return (
    <div className="ia-chat-output">
      <p>{t("interview.answer.hint")}</p>
      <Card title={t("interview.answer.title")}>
        <p className="ia-chat-question">{question.title}</p>
        <form className="ia-chat-form" onSubmit={(event) => void onSubmit(event)}>
          <label>
            {t("interview.answer.mine")}
            <textarea
              value={answer}
              rows={4}
              maxLength={6000}
              onChange={(event) => setAnswer(event.target.value)}
            />
          </label>
          <button className="ia-chat-primary" disabled={disabled || !answer.trim()}>
            {t("interview.answer.submit")}
          </button>
        </form>
      </Card>
    </div>
  );
}

function Conversation({
  sessionId,
  invalidId,
  renderExamConfig,
}: Props & { sessionId?: number; invalidId: boolean }) {
  const t = useT();
  const locale = useLocale();
  const { isDeveloper } = useWorkspaceSession();
  const english = locale === "en";
  const label = (zh: string, en: string) => (english ? en : zh);
  const navigate = useNavigate();
  const { key: locationKey } = useLocation();
  const navigationType = useNavigationType();
  const [params, setParams] = useSearchParams();
  const {
    session,
    generating,
    messages,
    error: readError,
    errorDetail: readErrorDetail,
    refresh,
    applyWorkflow,
  } = useConversation(sessionId);

  const run = session?.context.interview_workflow;
  const mockState = run?.id === "mock" ? mockInterviewProgress(run, messages) : undefined;
  const liveMockConditional =
    session?.conditional_workflow &&
    session.conditional_workflow.mode === "mock_adaptive" &&
    "step" in session.conditional_workflow &&
    session.conditional_workflow.step === run?.current
      ? session.conditional_workflow
      : undefined;
  const mockCanReanswerSameStage = Boolean(
    mockState?.phase === "ready" &&
      liveMockConditional &&
      "allow_same_stage_reanswer" in liveMockConditional &&
      liveMockConditional.allow_same_stage_reanswer,
  );
  const isMockAnswerActive = Boolean(
    run?.id === "mock" &&
      run.status === "running" &&
      (mockState?.phase === "answer" || mockCanReanswerSameStage),
  );

  const chatDraftKey = workspaceStorageKey("ia-chat-draft:" + (sessionId ?? "new"));
  const activeDraftKey =
    isMockAnswerActive && run
      ? workspaceStorageKey(
          `mock-draft:${sessionId}:${run.run_id}:${run.current}:${run.step_revision}`,
        )
      : chatDraftKey;

  const pressureStorageKey = workspaceStorageKey("cp-interviewer-pressure");
  const interruptStorageKey = workspaceStorageKey("cp-interviewer-interrupt");

  const [input, setInput] = useState(() => restore(activeDraftKey));
  const [selectedRole, setLocalRole] = useState<Role | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ErrorLike>(null);
  const [palette, setPalette] = useState(params.get("palette") === "1");
  const [inspectorOpen, setInspectorOpen] = useState(params.get("memory") === "1");
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>("memory");
  const [inspectedMessageId, setInspectedMessageId] = useState<number>();
  const [pendingMemoryCount, setPendingMemoryCount] = useState(0);
  const [memoryRefreshKey, setMemoryRefreshKey] = useState(0);
  const [pressure, setPressure] = useState<InterviewerPressure>(() =>
    readPressure(pressureStorageKey),
  );
  const [interruptEnabled, setInterruptEnabled] = useState(
    () => restore(interruptStorageKey) === "1",
  );
  const [mockIntroOpen, setMockIntroOpen] = useState(false);
  const [panel, setPanel] = useState<Panel>();
  const [question, setQuestion] = useState<Question>();
  const [replaceWorkflow, setReplaceWorkflow] = useState<Workflow>();
  const [benchmarkRevision, setBenchmarkRevision] = useState(0);
  const [hiddenReports, setHiddenReports] = useState<number[]>([]);
  const [copiedMessageId, setCopiedMessageId] = useState<number | null>(null);
  const [moreMenuMessageId, setMoreMenuMessageId] = useState<number | null>(null);
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
  const [stagingOverride, setStagingOverride] = useState<ImportStagingState | undefined>(undefined);
  const [commitCardOpen, setCommitCardOpen] = useState(false);
  const [uploadingImport, setUploadingImport] = useState(false);
  const [reviewMode, setReviewMode] = useState<ExamReviewMode>("direct");
  const [activeExamFocus, setActiveExamFocus] = useState<ActiveExamFocus | null>(null);
  const [boundExamTitle, setBoundExamTitle] = useState<string>("");
  const [splitDismissed, setSplitDismissed] = useState<boolean>(false);
  const [mobileSplitTab, setMobileSplitTab] = useState<"report" | "chat">("report");

  const {
    tasks: allWorkspaceTasks,
    chatTaskBindings,
    bindTaskToChat,
    setTaskCompactInChat,
    rebindUnscopedTasks,
    openDrawer: openTaskCenter,
  } = useTaskCenter();
  const currentSessionKey = sessionId != null ? String(sessionId) : "new";
  const sessionTasks = allWorkspaceTasks.filter(
    (task) =>
      task.source === "background_task" &&
      (chatTaskBindings[task.id]?.sessionKey === currentSessionKey ||
        (sessionId != null && task.origin_session_id === sessionId)),
  );
  const activeSessionExamTasks = sessionTasks.filter(
    (task) => task.status === "queued" || task.status === "running",
  );
  const hasActiveExamTask = activeSessionExamTasks.length > 0;
  const activeHandoffTasks = activeSessionExamTasks.filter((task) =>
    Boolean(chatTaskBindings[task.id]?.handoffNotice),
  );

  const active = useRef(true);
  const inFlight = useRef(false);
  const createdSession = useRef<number>();
  const pendingSend = useRef<{ signature: string; requestId: string }>();
  const mainRef = useRef<HTMLDivElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  useScrollbarGutter(mainRef, scroll);
  const composerTextareaRef = useRef<HTMLTextAreaElement | null>(null);
  const composerFileInputRef = useRef<HTMLInputElement | null>(null);
  const stickToEnd = useRef(true);
  const prevDraftKeyRef = useRef(activeDraftKey);
  const activeDraftKeyRef = useRef(activeDraftKey);
  activeDraftKeyRef.current = activeDraftKey;
  const prevCompletedIdRef = useRef<number | undefined>(undefined);
  const hasSeenCompletedRef = useRef(false);

  const latest = [...messages]
    .reverse()
    .find((message) => message.role === "assistant" && message.status === "completed");
  const inspectedMessage =
    (inspectedMessageId != null
      ? messages.find((message) => message.id === inspectedMessageId)
      : undefined) ?? latest;

  const report = positiveId(params.get("report"));
  const activeReportId =
    report ??
    (!splitDismissed && session?.context.active_exam_id
      ? positiveId(String(session.context.active_exam_id))
      : undefined);
  const reports = [
    ...new Set([...(report ? [report] : []), ...(session?.exam_reports ?? [])]),
  ].filter((id) => !hiddenReports.includes(id) && id !== activeReportId);
  const externalTopic = params.get("topic")?.trim().slice(0, 500);
  const externalPrompt = params.get("prompt")?.trim().slice(0, 4000);
  const externalFocusOrder = positiveId(params.get("focus"));
  const externalRubricCriterion = params.get("rubric")?.trim().slice(0, 200) || null;
  const externalSkill = params.get("skill");
  const linkedWorkflow = workflows.find((item) => item.id === externalSkill);
  const externalQuestion = positiveId(params.get("question"));
  const queryPanel: Panel | undefined = params.get("kind") === "jd" ? { intent: "jd" } : undefined;
  const visiblePanel = panel ?? queryPanel;
  const unavailable = invalidId || (!!sessionId && (!session || session.status !== "active"));

  const consumedPromptRef = useRef<string>("");
  const syncedExamBindRef = useRef<string>("");
  const reportArrivedAtRef = useRef<number | null>(null);
  const sentTurnSinceReportRef = useRef<boolean>(false);

  const hasMockRun = run?.id === "mock";
  const hasActiveMockRun = hasMockRun && run.status !== "completed";
  const showMockIntro =
    (!run || run.status === "completed") && (linkedWorkflow?.id === "mock" || mockIntroOpen);
  const isPracticePanel =
    visiblePanel?.intent === "practice" ||
    visiblePanel?.intent === "quiz" ||
    visiblePanel?.intent === "questions" ||
    visiblePanel?.intent === "exam" ||
    selectedRole === "exam";
  const composerMode: ComposerMode =
    isMockAnswerActive || showMockIntro || (hasActiveMockRun && !isPracticePanel)
      ? "mock"
      : isPracticePanel
        ? "practice"
        : "chat";

  // Sync draft when switching between normal chat and per-step mock answer draft
  useEffect(() => {
    if (prevDraftKeyRef.current !== activeDraftKey) {
      prevDraftKeyRef.current = activeDraftKey;
      setInput(restore(activeDraftKey));
    }
  }, [activeDraftKey]);

  // Bump memoryRefreshKey whenever a new assistant reply finishes
  useEffect(() => {
    const latestId = latest?.id;
    if (!hasSeenCompletedRef.current) {
      if (session || !sessionId) {
        hasSeenCompletedRef.current = true;
        prevCompletedIdRef.current = latestId;
      }
      return;
    }
    if (latestId && latestId !== prevCompletedIdRef.current) {
      prevCompletedIdRef.current = latestId;
      setMemoryRefreshKey((current) => current + 1);
    }
  }, [latest?.id, session, sessionId]);

  useEffect(() => {
    active.current = true;
    const openMemory = () => {
      setInspectorTab("memory");
      setInspectorOpen(true);
    };
    window.addEventListener("interview-memory-open", openMemory);
    return () => {
      active.current = false;
      window.removeEventListener("interview-memory-open", openMemory);
    };
  }, []);

  const activeStaging = stagingOverride ?? session?.context?.interview_import;

  useEffect(() => {
    setStagingOverride(undefined);
    setPendingFiles([]);
    setCommitCardOpen(false);
  }, [sessionId]);

  useEffect(() => {
    if (session?.context?.interview_import) {
      setStagingOverride(undefined);
      if (session.context.interview_import.show_commit_card) {
        setCommitCardOpen(true);
      }
    }
  }, [session?.context?.interview_import]);

  const explicitNew = !sessionId && params.get("new") === "1";
  useEffect(() => {
    if (!explicitNew || navigationType !== "PUSH") return;
    setInput("");
    remember(chatDraftKey, "");
    setLocalRole(null);
    setPanel(undefined);
    setQuestion(undefined);
    setPalette(false);
    setMockIntroOpen(false);
    setError(null);
    setPendingFiles([]);
    setStagingOverride(undefined);
    setCommitCardOpen(false);
    createdSession.current = undefined;
    pendingSend.current = undefined;
  }, [chatDraftKey, explicitNew, locationKey, navigationType]);

  const queryMemory = params.get("memory") === "1";
  const queryPalette = params.get("palette") === "1";
  useEffect(() => {
    if (queryMemory) {
      setInspectorTab("memory");
      setInspectorOpen(true);
    }
  }, [queryMemory]);
  useEffect(() => {
    if (queryPalette) setPalette(true);
  }, [queryPalette]);

  useEffect(() => {
    if (!externalQuestion) return;
    let current = true;
    void api
      .get<Question>(sessionsPath + "/question/" + externalQuestion)
      .then((found) => {
        if (current) setQuestion(found);
      })
      .catch((err) => {
        if (current) setError(normalizeError(err, errorText(err)));
      });
    return () => {
      current = false;
    };
  }, [externalQuestion]);

  // Sync active exam focus & persist active_exam_id binding on session when ?report= arrives
  useEffect(() => {
    if (!activeReportId) {
      setActiveExamFocus(null);
      return;
    }
    setSplitDismissed(false);
    setActiveExamFocus((prev) => {
      if (prev && prev.examId === activeReportId) {
        return boundExamTitle && prev.examTitle !== boundExamTitle
          ? { ...prev, examTitle: boundExamTitle }
          : prev;
      }
      return {
        examId: activeReportId,
        examTitle: boundExamTitle || undefined,
        orderNo: externalFocusOrder ?? session?.context.active_question_order ?? null,
        rubricCriterion: externalRubricCriterion,
      };
    });
  }, [activeReportId, boundExamTitle, externalFocusOrder, externalRubricCriterion, session?.context.active_question_order]);

  useEffect(() => {
    if (!sessionId || !report || unavailable) return;
    const key = `${sessionId}:${report}`;
    if (syncedExamBindRef.current === key) return;
    if (session?.context.active_exam_id === report) {
      syncedExamBindRef.current = key;
      return;
    }
    syncedExamBindRef.current = key;
    void api
      .patch(sessionPath(sessionId), {
        active_exam_id: report,
        ...(externalFocusOrder ? { active_question_order: externalFocusOrder } : {}),
      })
      .catch(() => {});
  }, [sessionId, report, externalFocusOrder, session?.context.active_exam_id, unavailable]);

  // UX-RSI telemetry: detect fast bounce out of ?report= chat without engaging
  useEffect(() => {
    if (!report) return;
    reportArrivedAtRef.current = Date.now();
    sentTurnSinceReportRef.current = false;
    return () => {
      if (reportArrivedAtRef.current != null && !sentTurnSinceReportRef.current) {
        const elapsedMs = Date.now() - reportArrivedAtRef.current;
        if (elapsedMs >= 500 && elapsedMs <= 20_000) {
          trackReportChatBounce(report, elapsedMs);
        }
      }
      reportArrivedAtRef.current = null;
    };
  }, [report]);

  // Auto-consume ?prompt= deep-link arriving from ExamReport (once per prompt signature)
  useEffect(() => {
    if (!externalPrompt || unavailable || generating || busy) return;
    const sig = `${sessionId ?? "new"}:${report ?? 0}:${externalFocusOrder ?? 0}:${externalPrompt}`;
    if (consumedPromptRef.current === sig) return;
    consumedPromptRef.current = sig;
    removeQuery("prompt", "focus", "rubric");
    setMobileSplitTab("chat");
    const targetExamId = report ?? activeReportId;
    if (targetExamId) {
      setActiveExamFocus({
        examId: targetExamId,
        examTitle: boundExamTitle || undefined,
        orderNo: externalFocusOrder ?? null,
        rubricCriterion: externalRubricCriterion,
      });
    }
    void sendMessage(externalPrompt, "coach", {
      examReview: targetExamId
        ? {
            examId: targetExamId,
            examOrderNo: externalFocusOrder ?? null,
            reviewMode,
            rubricCriterion: externalRubricCriterion,
          }
        : undefined,
    });
  }, [externalPrompt, unavailable, generating, busy, sessionId, report, activeReportId, externalFocusOrder, externalRubricCriterion, boundExamTitle, reviewMode]);

  const lastReplyText = messages[messages.length - 1]?.content;
  useEffect(() => {
    const element = scroll.current;
    if (element && stickToEnd.current) element.scrollTop = element.scrollHeight;
  }, [
    messages.length,
    lastReplyText,
    visiblePanel?.intent,
    visiblePanel?.focus,
    run?.revision,
    question?.id,
    report,
  ]);

  function removeQuery(...keys: string[]) {
    if (!keys.some((key) => params.has(key))) return;
    const next = new URLSearchParams(params);
    keys.forEach((key) => next.delete(key));
    setParams(next, { replace: true });
  }

  function put(value: string) {
    setInput(value);
    remember(activeDraftKey, value);
  }

  function updatePressure(next: InterviewerPressure) {
    setPressure(next);
    remember(pressureStorageKey, next);
  }

  function updateInterruptEnabled(next: boolean) {
    setInterruptEnabled(next);
    remember(interruptStorageKey, next ? "1" : "");
  }

  function openInspector(tab: InspectorTab, messageId?: number) {
    if (messageId != null) setInspectedMessageId(messageId);
    setInspectorTab(tab);
    setInspectorOpen(true);
  }

  function closeInspector() {
    setInspectorOpen(false);
    removeQuery("memory");
  }

  function toggleInspectorTab(tab: InspectorTab) {
    if (inspectorOpen && inspectorTab === tab) {
      closeInspector();
    } else {
      openInspector(tab);
    }
  }

  function withPressureDirective(prompt: string) {
    const styleLine = english
      ? pressure === "gentle"
        ? "[Interviewer style: Gentle guidance]"
        : pressure === "stress"
          ? "[Interviewer style: High-pressure stress follow-ups]"
          : "[Interviewer style: Realistic interview]"
      : pressure === "gentle"
        ? "[面试官风格：温和引导]"
        : pressure === "stress"
          ? "[面试官风格：压力追问]"
          : "[面试官风格：真实面试]";
    const interruptLine = interruptEnabled
      ? english
        ? " [Follow-up interruptions enabled]"
        : " [允许打断追问]"
      : "";
    return `${prompt}\n${styleLine}${interruptLine}`;
  }

  async function perform(operation: () => Promise<void>) {
    if (inFlight.current) return false;
    inFlight.current = true;
    setBusy(true);
    setError(null);
    try {
      await operation();
      return true;
    } catch (err) {
      if (active.current) setError(normalizeError(err, errorText(err)));
      return false;
    } finally {
      inFlight.current = false;
      if (active.current) setBusy(false);
    }
  }

  async function ensureSession(topic: string) {
    const id = sessionId ?? createdSession.current;
    if (id) return id;
    const created = await api.post<Session>(sessionsPath, {
      source_type: "free",
      topic: topic.slice(0, 8000),
      title: topic.replace(/\s+/g, " ").slice(0, 80),
      ...(activeReportId ? { active_exam_id: activeReportId } : {}),
    });
    createdSession.current = created.id;
    notifyHistory();
    return created.id;
  }

  async function moveTo(id: number) {
    notifyHistory();
    if (!active.current) return;
    if (id === sessionId) {
      await refresh().catch(() => {});
    } else {
      if (!sessionId) {
        rebindUnscopedTasks(id);
      }
      navigate(chatUrl(id, report), { replace: true });
    }
  }

  async function sendTo(
    id: number,
    content: string,
    role: Role,
    details: {
      projectId?: number;
      questionId?: number;
      mock?: { run: WorkflowRun; purpose: MockPurpose };
      examReview?: {
        examId: number;
        examOrderNo?: number | null;
        reviewMode?: ExamReviewMode;
        rubricCriterion?: string | null;
      };
    } = {},
  ) {
    const body = {
      content,
      agent_role: role,
      action:
        details.mock?.purpose === "mock_answer"
          ? "critique"
          : studyAction(role, content, details.questionId),
      mode: "auto",
      project_id: details.projectId,
      agent_question_id: details.questionId,
      ...(details.examReview
        ? {
            exam_id: details.examReview.examId,
            ...(details.examReview.examOrderNo ? { exam_order_no: details.examReview.examOrderNo } : {}),
            ...(details.examReview.reviewMode ? { review_mode: details.examReview.reviewMode } : {}),
            ...(details.examReview.rubricCriterion
              ? { rubric_criterion: details.examReview.rubricCriterion }
              : {}),
          }
        : {}),
      ...(details.mock
        ? {
            purpose: details.mock.purpose,
            workflow_run_id: details.mock.run.run_id,
            workflow_step: details.mock.run.current,
            workflow_revision: details.mock.run.revision,
          }
        : {}),
    };
    const signature = JSON.stringify(body);
    const requestId =
      pendingSend.current?.signature === signature
        ? pendingSend.current.requestId
        : crypto.randomUUID();
    pendingSend.current = { signature, requestId };
    await api.post(sessionPath(id) + "/messages", { ...body, request_id: requestId });
    pendingSend.current = undefined;
  }

  async function sendMessage(
    content: string,
    role: Role,
    options: {
      projectId?: number;
      questionId?: number;
      fromComposer?: boolean;
      mock?: { run: WorkflowRun; purpose: MockPurpose };
      examReview?: {
        examId: number;
        examOrderNo?: number | null;
        reviewMode?: ExamReviewMode;
        rubricCriterion?: string | null;
      };
    } = {},
  ) {
    if (!content.trim() || unavailable || generating) return false;
    if (run?.id === "mock" && run.status !== "completed" && !options.mock) {
      setError(
        english
          ? "Use the interview bar or unified answer mode to answer, retry, pause or continue this stage."
          : "请在模拟面试栏或统一作答框中作答、重试、暂停或继续当前环节。",
      );
      return false;
    }
    sentTurnSinceReportRef.current = true;
    const draftKeyBeforeSend = activeDraftKey;
    return perform(async () => {
      const id = await ensureSession(content);
      try {
        await sendTo(id, content, role, options);
      } catch (err) {
        if (id === sessionId) await moveTo(id);
        throw err;
      }
      if (options.fromComposer) {
        remember(draftKeyBeforeSend, "");
        if (active.current && activeDraftKeyRef.current === draftKeyBeforeSend) {
          setInput("");
        }
      }
      stickToEnd.current = true;
      await moveTo(id);
    });
  }

  function handleAskFromExamPane(payload: ExamReviewAskPayload) {
    setActiveExamFocus({
      examId: payload.examId,
      examTitle: payload.examTitle,
      orderNo: payload.orderNo,
      questionTitle: payload.questionTitle,
      verdict: payload.verdict,
      rubricCriterion: payload.rubricCriterion ?? null,
    });
    setMobileSplitTab("chat");
    trackReportQuestionAsk({
      examId: payload.examId,
      orderNo: payload.orderNo,
      verdict: payload.verdict,
      reviewMode,
      viaRubric: Boolean(payload.rubricCriterion),
    });
    if (sessionId && payload.orderNo != null) {
      void api
        .patch(sessionPath(sessionId), {
          active_exam_id: payload.examId,
          active_question_order: payload.orderNo,
        })
        .catch(() => {});
    }
    void sendMessage(payload.prompt, "coach", {
      examReview: {
        examId: payload.examId,
        examOrderNo: payload.orderNo,
        reviewMode,
        rubricCriterion: payload.rubricCriterion ?? null,
      },
    });
  }

  async function updateWorkflow(operation: WorkflowOperation) {
    if (unavailable) return false;
    return perform(async () => {
      const id =
        sessionId ??
        (await ensureSession(
          workflows.find(
            (item) => operation.operation === "start" && operation.workflow === item.id,
          )?.name ?? "技能对话",
        ));
      let moved = false;
      try {
        const workflow = await api.patch<WorkflowRun>(sessionPath(id) + "/interview-workflow", {
          ...operation,
          expected_revision: run?.revision ?? 0,
        });
        if (id === sessionId && active.current) applyWorkflow(workflow);
        if (
          workflow.id === "mock" &&
          workflow.status === "running" &&
          (operation.operation === "advance" ||
            operation.operation === "skip" ||
            operation.operation === "converge")
        ) {
          const isFinalReport = workflow.current === workflow.steps.length - 1;
          const baseQuestionPrompt = english
            ? "Ask the current stage question."
            : "请开始当前环节，一次只问一个问题。";
          try {
            await sendTo(
              id,
              isFinalReport ? baseQuestionPrompt : withPressureDirective(baseQuestionPrompt),
              "interviewer",
              {
                mock: {
                  run: workflow,
                  purpose: isFinalReport ? "mock_report" : "mock_question",
                },
              },
            );
          } finally {
            moved = true;
            await moveTo(id);
          }
        }
      } catch (err) {
        await refresh().catch(() => {});
        throw err;
      }
      if (!moved) await moveTo(id);
    });
  }

  async function start(workflow: Workflow, topic?: string, force = false, fromComposer = false) {
    const definition = workflows.find((item) => item.id === workflow);
    if (!definition || unavailable || generating) return;
    if (run && run.status !== "completed" && !force) {
      setReplaceWorkflow(workflow);
      return;
    }
    const draftKeyBeforeStart = activeDraftKey;
    return perform(async () => {
      const id = await ensureSession(
        (workflow === "mock" && english ? "Full mock interview" : definition.name) +
          (topic ? " · " + topic : ""),
      );
      const started = await api.patch<WorkflowRun>(sessionPath(id) + "/interview-workflow", {
        operation: "start",
        workflow,
        expected_revision: run?.revision ?? 0,
      });
      try {
        if (fromComposer) {
          remember(draftKeyBeforeStart, "");
          if (active.current && activeDraftKeyRef.current === draftKeyBeforeStart) {
            setInput("");
          }
        }
        if (active.current) {
          setMockIntroOpen(false);
          const mockBasePrompt =
            (english
              ? "Start with preparation. Ask about my target role and practice goals."
              : "请从准备环节开始，先问我的目标岗位和练习方向。") + (topic ? "\n" + topic : "");
          await sendTo(
            id,
            workflow === "mock"
              ? withPressureDirective(mockBasePrompt)
              : definition.prompt + (topic ? "\n主题：" + topic : ""),
            definition.role,
            workflow === "mock" ? { mock: { run: started, purpose: "mock_question" } } : {},
          );
        }
      } finally {
        stickToEnd.current = true;
        await moveTo(id);
      }
    });
  }

  function open(intent: Panel["intent"], topic?: string, focus?: number) {
    stickToEnd.current = true;
    setMockIntroOpen(false);
    setPanel({ intent, topic, focus });
  }

  function showRole(role: Role | null) {
    setLocalRole(role);
    if (role) open(roleActions[role]);
  }

  function handleModeChange(next: ComposerMode) {
    if (next === "mock") {
      setPanel(undefined);
      if (selectedRole === "exam") setLocalRole(null);
      setMockIntroOpen(true);
      return;
    }
    setMockIntroOpen(false);
    removeQuery("skill");
    if (next === "practice") {
      open(sessionId ? "practice" : "questions");
      return;
    }
    if (selectedRole === "exam") setLocalRole(null);
    if (
      visiblePanel?.intent === "practice" ||
      visiblePanel?.intent === "quiz" ||
      visiblePanel?.intent === "questions" ||
      visiblePanel?.intent === "exam"
    ) {
      setPanel(undefined);
    }
  }

  function handleAddFiles(incoming: File[]) {
    if (!incoming.length) return;
    const valid: File[] = [];
    for (const f of incoming) {
      if (f.size > 12 * 1024 * 1024) {
        setError(
          label(
            `文件「${f.name}」超过 12MB 上限，请压缩后再上传。`,
            `File "${f.name}" exceeds the 12MB limit.`,
          ),
        );
        continue;
      }
      valid.push(f);
    }
    if (!valid.length) return;
    setPendingFiles((prev) => {
      const merged = [...prev];
      for (const f of valid) {
        if (merged.length >= 6) break;
        if (!merged.some((ex) => ex.name === f.name && ex.size === f.size)) {
          merged.push(f);
        }
      }
      if (prev.length + valid.length > 6) {
        setError(label("单次最多同时上传 6 个附件。", "Up to 6 files per upload."));
      }
      return merged;
    });
  }

  function handleRemoveFile(index: number) {
    setPendingFiles((prev) => prev.filter((_, idx) => idx !== index));
  }

  async function patchImportStaging(payload: Record<string, unknown>): Promise<ImportStagingState | undefined> {
    if (!sessionId) return undefined;
    const res = await api.patch<{ staging: ImportStagingState }>(
      sessionPath(sessionId) + "/import-staging",
      payload,
    );
    if (res?.staging && active.current) {
      setStagingOverride(res.staging);
      if (res.staging.show_commit_card) setCommitCardOpen(true);
    }
    return res?.staging;
  }

  async function handleSelectImportQuestion(index: number, item: ImportStagingItem) {
    if (!sessionId || busy || generating || unavailable) return;
    await patchImportStaging({ active_index: index }).catch(() => {});
    const prompt = english
      ? `Walk me through Question ${item.order_no}: "${item.title}". Use teaching visual cards where helpful.`
      : `请精讲第 ${item.order_no} 题：「${item.title}」，按需调用可视化教学卡片帮我彻底理解。`;
    await sendMessage(prompt, "coach");
  }

  async function handleAdvanceImportQuestion() {
    if (!sessionId || !activeStaging || busy || generating || unavailable) return;
    const items = activeStaging.items ?? [];
    const curIdx = Math.max(0, Math.min(items.length - 1, activeStaging.active_index ?? 0));
    const nextIdx = items.findIndex((it, idx) => idx > curIdx && it.teach_status !== "covered");
    if (nextIdx < 0) {
      setCommitCardOpen(true);
      await patchImportStaging({ mark_covered_index: curIdx, show_commit_card: true }).catch(() => {});
      return;
    }
    const target = items[nextIdx];
    await patchImportStaging({ mark_covered_index: curIdx, active_index: nextIdx }).catch(() => {});
    const prompt = english
      ? `I got Question ${curIdx + 1}. Please move on to Question ${target.order_no}: "${target.title}".`
      : `第 ${curIdx + 1} 题我理解了，请继续精讲第 ${target.order_no} 题：「${target.title}」。`;
    await sendMessage(prompt, "coach");
  }

  async function handleToggleSelectCurrentImport() {
    if (!sessionId || !activeStaging || busy) return;
    const items = activeStaging.items ?? [];
    const cur = items[Math.max(0, Math.min(items.length - 1, activeStaging.active_index ?? 0))];
    if (!cur || cur.saved_question_id) return;
    await patchImportStaging({
      toggle_item_id: cur.item_id,
      selected_to_save: !cur.selected_to_save,
    }).catch(() => {});
  }

  async function handleOpenCommitCard() {
    setCommitCardOpen(true);
    stickToEnd.current = true;
    if (sessionId && activeStaging && !activeStaging.show_commit_card) {
      await patchImportStaging({ show_commit_card: true }).catch(() => {});
    }
  }

  async function send() {
    if ((!input.trim() && pendingFiles.length === 0) || unavailable || generating || busy) return;
    const raw = input.trim();

    if (pendingFiles.length > 0) {
      const filesToSend = [...pendingFiles];
      const draftKeyBeforeSend = activeDraftKey;
      await perform(async () => {
        setUploadingImport(true);
        try {
          const topicHint = raw || filesToSend.map((f) => f.name).join("、");
          const id = await ensureSession(topicHint);
          const form = new FormData();
          for (const f of filesToSend) form.append("files", f);
          if (raw) form.set("instruction", raw);
          form.set("request_id", crypto.randomUUID());
          const res = await api.upload<{ import_staging?: ImportStagingState }>(
            sessionPath(id) + "/import-materials",
            form,
          );
          remember(draftKeyBeforeSend, "");
          if (active.current) {
            setPendingFiles([]);
            if (activeDraftKeyRef.current === draftKeyBeforeSend) setInput("");
            if (id === sessionId && res?.import_staging) {
              setStagingOverride(res.import_staging);
            }
          }
          stickToEnd.current = true;
          await moveTo(id);
        } finally {
          if (active.current) setUploadingImport(false);
        }
      });
      return;
    }

    // Concurrency boundary: if AI Live Exam generation is running in this chat,
    // gracefully collapse it into a 1-line background bar, notify the user, and answer normally.
    if (activeSessionExamTasks.length > 0) {
      for (const task of activeSessionExamTasks) {
        setTaskCompactInChat(task.id, true, { sessionId, handoffNotice: true });
      }
    }

    const workflow = requestedWorkflow(raw);
    if (workflow) {
      await start(workflow, externalTopic, false, true);
      return;
    }
    const command = run && workflowCommand(raw);
    if (command) {
      if (command.operation === "change") {
        const original = /^(?:把|将)(.+?)(?:换成|改为|改成)/.exec(raw)?.[1].trim();
        const index = run.steps.findIndex(
          (step, at) => at >= run.current && original?.startsWith(step),
        );
        if (index >= 0) command.step = index;
        else if (original && !/^(?:当前|这一?步|这道题)/.test(original)) {
          setError("没找到「" + original + "」。请在技能卡里选择要修改的步骤。");
          return;
        }
      }
      const draftKeyBeforeCommand = activeDraftKey;
      if (await updateWorkflow(command)) {
        remember(draftKeyBeforeCommand, "");
        if (active.current && activeDraftKeyRef.current === draftKeyBeforeCommand) {
          setInput("");
        }
      }
      return;
    }
    if (isMockAnswerActive && run) {
      await sendMessage(raw, "interviewer", {
        fromComposer: true,
        mock: { run, purpose: "mock_answer" },
      });
      return;
    }
    const parsed = parsePrompt(raw, selectedRole);
    const isExplicitCoachReset = /^\/coach(?:\s|$)/i.test(raw.trim());
    if (parsed.kind === "select") {
      showRole(parsed.role);
      if (
        parsed.role === "coach" &&
        sessionId &&
        session?.active_mode &&
        session.active_mode !== "free"
      ) {
        if (session.active_mode === "mock") {
          try { track("mock.abandon", undefined, { reason: "role_switch" }); } catch { /* best-effort */ }
        }
        await perform(async () => {
          await api.patch(sessionPath(sessionId), { active_mode: "free" });
          await moveTo(sessionId);
        });
      }
      put("");
      setPalette(false);
      removeQuery("palette");
      return;
    }
    if (
      isExplicitCoachReset &&
      sessionId &&
      session?.active_mode &&
      session.active_mode !== "free"
    ) {
      if (session.active_mode === "mock") {
        try { track("mock.abandon", undefined, { reason: "coach_reset" }); } catch { /* best-effort */ }
      }
      await api.patch(sessionPath(sessionId), { active_mode: "free" }).catch(() => {});
    }
    const lastCompleted = [...messages].reverse().find((m) => m.role === "assistant" && m.status === "completed");
    if (lastCompleted?.created_at) {
      const ageMs = Date.now() - Date.parse(lastCompleted.created_at);
      if (Number.isFinite(ageMs) && ageMs >= 0 && ageMs <= 30_000) {
        try { track("chat.quick_reask", undefined, { age_ms: Math.round(ageMs) }); } catch { /* best-effort */ }
      }
    }
    if (
      !activeReportId &&
      /(?:复盘|讲讲|分析|看看).{0,8}(?:考试|试卷|错题|测验)|(?:这次|上次|刚才|刚考完).{0,6}(?:考试|测验)/i.test(
        parsed.content,
      )
    ) {
      trackUnlinkedExamReview(sessionId, Boolean(session?.exam_reports?.length));
    }
    if (
      await sendMessage(parsed.content, parsed.role, {
        fromComposer: true,
        examReview: activeReportId
          ? {
              examId: activeReportId,
              examOrderNo: activeExamFocus?.orderNo ?? null,
              reviewMode,
              rubricCriterion: activeExamFocus?.rubricCriterion ?? null,
            }
          : undefined,
      })
    ) {
      setPalette(false);
      if (parsed.intent === visiblePanel?.intent) setPanel(undefined);
    }
  }

  async function changeReply(message: Message, operation: "interrupt" | "retry") {
    if (!sessionId) return;
    try {
      track(operation === "interrupt" ? "chat.stop_stream" : "chat.regenerate", undefined, {
        message_id: message.id,
      });
    } catch { /* best-effort */ }
    await perform(async () => {
      await api.post(
        sessionPath(sessionId) +
          "/messages/" +
          message.id +
          "/" +
          operation +
          (operation === "interrupt" ? "?expected_attempt=" + message.attempt : ""),
      );
      await moveTo(sessionId);
    });
  }

  function pickQuestion(title: string, id?: number) {
    if (id) {
      setQuestion({ id, title });
      stickToEnd.current = true;
    } else {
      put("请带我练习「" + title + "」。先说明这项练习考察什么，再给我一道题。");
    }
  }

  function renderPanel(activePanel: Panel, reply?: Message) {
    const { intent, topic, focus } = activePanel;
    switch (intent) {
      case "exam": {
        const subject = examTopic(topic) ?? externalTopic;
        return (
          <div className="ia-chat-output">
            {renderExamConfig ? (
              renderExamConfig({
                sessionId,
                topic: subject,
                onDismiss: () => {
                  setPanel(undefined);
                  removeQuery("kind");
                },
                onLiveExamStarted: (task) => {
                  bindTaskToChat(task.id, sessionId);
                  setPanel(undefined);
                  removeQuery("kind");
                  stickToEnd.current = true;
                },
              })
            ) : (
              <Card title={t("interview.exam.config")}>
                <Link to={examConfigUrl(sessionId, subject)}>{t("interview.exam.configure")}</Link>
              </Card>
            )}
          </div>
        );
      }
      case "benchmark":
        return <BenchmarkCard key={benchmarkRevision} />;
      case "history":
        return <HistoryCard sessionId={sessionId} />;
      case "plan":
        return <PlanCard practice={pickQuestion} />;
      case "questions":
        return <QuestionSearchCard content={topic ?? ""} select={pickQuestion} />;
      case "jd":
        return (
          <JdCard
            initial={materialText(topic)}
            onSaved={() => setBenchmarkRevision((current) => current + 1)}
          />
        );
      case "import":
        return <MaterialCard initial={materialText(topic)} sessionId={sessionId} />;
      case "flashcard":
        return <Flashcards />;
      case "project":
        return (
          <ProjectCard
            choose={(id, title) =>
              void sendMessage(
                "请结合「" +
                  title +
                  "」的项目资料，帮我用 STAR 梳理本人贡献。明确还需要我补充哪些事实。",
                "resume",
                { projectId: id },
              )
            }
          />
        );
      case "practice":
      case "quiz":
        return sessionId ? (
          <PracticeCard
            key={focus ?? reply?.id ?? latest?.id ?? "pending"}
            sessionId={sessionId}
            focus={focus ?? reply?.id ?? latest?.id}
            kind={intent === "quiz" ? "quiz" : "explain"}
            disabled={unavailable || !!generating}
          />
        ) : (
          <Card
            title={
              intent === "quiz" ? t("interview.practice.quiz") : t("interview.practice.explain")
            }
          >
            <p>{t("interview.practice.hint")}</p>
          </Card>
        );
    }
  }

  const showMockGuide = hasMockRun || showMockIntro;
  const mockGuideRun = hasActiveMockRun
    ? run
    : showMockIntro
      ? undefined
      : hasMockRun
        ? run
        : undefined;

  const mockGuideElement = showMockGuide ? (
    <MockInterviewGuide
      key={`${mockGuideRun?.run_id ?? "intro"}:${mockGuideRun?.step_revision ?? 0}`}
      run={mockGuideRun}
      messages={messages}
      busy={busy || unavailable}
      canConverge={Boolean(
        liveMockConditional?.can_converge ||
          liveMockConditional?.transition === "CONVERGE_TO_REPORT",
      )}
      pressure={pressure}
      onOpenPressure={() => openInspector("pressure")}
      onFocusComposer={() => composerTextareaRef.current?.focus?.()}
      onCloseIntro={
        !mockGuideRun
          ? () => {
              setMockIntroOpen(false);
              removeQuery("skill");
            }
          : undefined
      }
      start={() => void start("mock", externalTopic)}
      send={(purpose, content) =>
        run
          ? sendMessage(
              purpose === "mock_question" ? withPressureDirective(content) : content,
              "interviewer",
              { mock: { run, purpose } },
            )
          : Promise.resolve(false)
      }
      update={updateWorkflow}
      retry={(message) => void changeReply(message, "retry")}
    />
  ) : null;

  const mockStageIndex = run ? Math.min(run.current, 5) : 0;
  const mockStageName = run
    ? english
      ? (enMockStageNames[mockStageIndex] ?? run.steps[mockStageIndex] ?? "")
      : (run.steps[mockStageIndex] ?? "")
    : "";

  const isMinimalEmpty =
    !sessionId &&
    !invalidId &&
    messages.length === 0 &&
    !report &&
    !visiblePanel &&
    !showMockIntro &&
    sessionTasks.length === 0;

  async function copyReplyText(messageId: number, content: string) {
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(content);
      }
      setCopiedMessageId(messageId);
      setTimeout(() => {
        setCopiedMessageId((cur) => (cur === messageId ? null : cur));
      }, 1800);
    } catch {
      /* Clipboard optional */
    }
  }

  const isSplitExamOpen = Boolean(activeReportId);

  return (
    <section className="ia-chat" aria-label={t("interview.workspace")}>
      {isSplitExamOpen && (
        <div className="ia-split-mobile-tabs" role="tablist" aria-label={label("复盘视图切换", "Review view switcher")}>
          <button
            type="button"
            role="tab"
            aria-selected={mobileSplitTab === "report"}
            className={`ia-split-mobile-tab${mobileSplitTab === "report" ? " is-active" : ""}`}
            onClick={() => setMobileSplitTab("report")}
          >
            {label(`诊断报告 #${activeReportId}`, `Report #${activeReportId}`)}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mobileSplitTab === "chat"}
            className={`ia-split-mobile-tab${mobileSplitTab === "chat" ? " is-active" : ""}`}
            onClick={() => setMobileSplitTab("chat")}
          >
            {label("AI 精讲对话", "AI Tutor Chat")}
          </button>
        </div>
      )}
      <div
        className="ia-chat-workspace"
        data-inspector-open={inspectorOpen ? "true" : "false"}
        data-split-exam={isSplitExamOpen ? "true" : "false"}
        data-mobile-split-tab={mobileSplitTab}
      >
        {isSplitExamOpen && activeReportId && (
          <aside className="ia-chat-exam-split" data-testid="chat-split-exam-pane">
            <ExamReviewPane
              examId={activeReportId}
              compact
              activeOrderNo={activeExamFocus?.orderNo ?? null}
              originSessionId={sessionId}
              onAskQuestion={handleAskFromExamPane}
              onReportLoaded={(loaded) => setBoundExamTitle(loaded.title)}
              onClose={() => {
                setSplitDismissed(true);
                setActiveExamFocus(null);
                removeQuery("report", "focus", "rubric");
              }}
            />
          </aside>
        )}
        <div className="ia-chat-main" ref={mainRef}>
          {isSplitExamOpen && activeReportId && (
            <div className="ia-tutor-mode-bar" data-testid="exam-tutor-mode-bar">
              <div className="ia-tutor-bound-pill">
                <KitIcon name="target" size={13} />
                <span>
                  {label(
                    `已绑定考试 #${activeReportId}${boundExamTitle ? ` · ${boundExamTitle}` : ""}`,
                    `Bound Exam #${activeReportId}${boundExamTitle ? ` · ${boundExamTitle}` : ""}`,
                  )}
                </span>
              </div>
              <div
                className="ia-tutor-mode-pills"
                role="group"
                aria-label={label("AI 精讲教学模式", "AI Tutor teaching mode")}
              >
                {(
                  [
                    { id: "direct" as const, zh: "直讲精解", en: "Direct" },
                    { id: "socratic" as const, zh: "苏格拉底引导", en: "Socratic" },
                    { id: "interviewer" as const, zh: "面试官追问", en: "Interviewer" },
                  ]
                ).map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    aria-pressed={reviewMode === m.id}
                    className={`ia-tutor-mode-pill${reviewMode === m.id ? " is-active" : ""}`}
                    onClick={() => setReviewMode(m.id)}
                  >
                    {label(m.zh, m.en)}
                  </button>
                ))}
              </div>
            </div>
          )}
          <div
            className={`ia-chat-scroll${isMinimalEmpty ? " is-minimal-empty" : ""}`}
            ref={scroll}
            onScroll={(event) => {
              const element = event.currentTarget;
              stickToEnd.current =
                element.scrollHeight - element.clientHeight - element.scrollTop < 96;
            }}
          >
            <div className="ia-chat-content">
              {!isMinimalEmpty && (
                <header className="ia-chat-heading ia-chat-heading--minimal">
                  <h1>{session?.title || t("interview.heading")}</h1>
                </header>
              )}

              {session?.active_mode && session.active_mode !== "free" && (
                <ConditionalWorkflowBanner
                  activeMode={session.active_mode}
                  workflowRun={run}
                  projectState={session.context?.project_subagent_state}
                  liveConditional={session.conditional_workflow}
                  disabled={busy || !!generating || unavailable}
                  isDeveloper={isDeveloper}
                  onExitMode={() =>
                    void perform(async () => {
                      await api.patch(sessionPath(session.id), { active_mode: "free" });
                      await moveTo(session.id);
                    })
                  }
                />
              )}

              {activeStaging?.items?.length ? (
                <SessionInterviewChecklistBar
                  staging={activeStaging}
                  busy={busy || !!generating || unavailable}
                  onSelectQuestion={(idx, item) => void handleSelectImportQuestion(idx, item)}
                  onOpenCommitCard={() => void handleOpenCommitCard()}
                />
              ) : null}

              {mockGuideRun && mockGuideElement}

              {isMinimalEmpty && (
                <section
                  className="ia-minimal-hero"
                  data-testid="minimal-chat-hero"
                  aria-label={label("开始对话", "Start conversation")}
                >
                  <h1>{label("今天想从哪场面试开始？", "What should we practice today?")}</h1>
                  <p>
                    {label(
                      "直接提问，或一键发起 AI 实时出卷与模拟面试。按 / 或点击左下角 + 可随时调出工具。",
                      "Ask anything directly, or launch an AI Live Exam or Mock Interview. Type / or click + for tools.",
                    )}
                  </p>
                  <div className="ia-minimal-hero-chips">
                    <button
                      type="button"
                      className="ia-minimal-hero-chip"
                      onClick={() => open("exam")}
                    >
                      <KitIcon name="sparkles" size={14} />
                      <span>{label("AI 实时出卷 · RAG / Agent", "AI Live Exam · RAG / Agent")}</span>
                    </button>
                    <button
                      type="button"
                      className="ia-minimal-hero-chip"
                      onClick={() => handleModeChange("mock")}
                    >
                      <KitIcon name="target" size={14} />
                      <span>{label("开始一场模拟面试", "Start a mock interview")}</span>
                    </button>
                    <button
                      type="button"
                      className="ia-minimal-hero-chip"
                      onClick={() => open("jd")}
                    >
                      <KitIcon name="file" size={14} />
                      <span>{label("粘贴 JD 对标能力差距", "Paste JD to benchmark gaps")}</span>
                    </button>
                    <button
                      type="button"
                      className="ia-minimal-hero-chip"
                      onClick={() => composerFileInputRef.current?.click()}
                    >
                      <KitIcon name="paperclip" size={14} />
                      <span>{label("上传面经截图 / 文档逐题精讲", "Upload interview notes / screenshots")}</span>
                    </button>
                  </div>
                  <FirstActionStarters
                    onStartLiveExam={() => open("exam")}
                    onStartMock={() => handleModeChange("mock")}
                  />
                </section>
              )}

              {invalidId && (
                <p role="alert">
                  {t("interview.conversation.invalid")}{" "}
                  <Link to="/chat?new=1">{t("interview.conversation.new")}</Link>
                </p>
              )}
              {readError && (
                <ErrorNotice
                  error={readErrorDetail ?? readError}
                  onRetry={() => void refresh().catch(() => {})}
                />
              )}
              {sessionId && !session && !readError && (
                <p role="status">{t("interview.conversation.loading")}</p>
              )}
              {session?.status === "ended" && (
                <div className="ia-chat-actions">
                  <p>{t("interview.conversation.ended")}</p>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      void perform(async () => {
                        await api.patch(sessionPath(session.id), { status: "active" });
                        await moveTo(session.id);
                      })
                    }
                  >
                    {t("interview.conversation.resume")}
                  </button>
                </div>
              )}

              {replaceWorkflow && (
                <Card title={t("interview.workflow.replace")}>
                  <p>{t("interview.workflow.replaceHint")}</p>
                  <div className="ia-chat-actions">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        const next = replaceWorkflow;
                        setReplaceWorkflow(undefined);
                        void start(next, externalTopic, true, requestedWorkflow(input) === next);
                      }}
                    >
                      {t("interview.workflow.switch")}
                    </button>
                    <button type="button" onClick={() => setReplaceWorkflow(undefined)}>
                      {t("interview.cancel")}
                    </button>
                  </div>
                </Card>
              )}

              {messages.map((message, index) => {
                if (message.role === "user")
                  return (
                    <article
                      className="ia-chat-user"
                      key={message.id}
                      aria-label={t("interview.message.mine")}
                    >
                      <div className="cp-user-bubble-body">
                        {message.attachments?.length ? (
                          <div className="cp-user-attachments" data-testid="user-message-attachments">
                            {message.attachments.map((att, attIdx) => (
                              <span key={`${att.name}:${attIdx}`} className="cp-user-attach-chip">
                                <KitIcon name={att.kind === "image" ? "file" : "paperclip"} size={12} />
                                <span>{att.name}</span>
                                <small>{att.mode === "vision" ? "Vision" : att.mode === "ocr" ? "OCR" : "Doc"}</small>
                              </span>
                            ))}
                          </div>
                        ) : null}
                        <p>{message.content}</p>
                      </div>
                      <span aria-hidden="true">{t("interview.message.me")}</span>
                    </article>
                  );
                const user =
                  index > 0 && messages[index - 1].request_id === message.request_id
                    ? messages[index - 1]
                    : undefined;
                const intent =
                  !user?.workflow &&
                  user?.agent_role &&
                  parsePrompt(user.content, user.agent_role).intent;
                const role = roles.find((item) => item.id === message.agent_role);
                const roleTitle =
                  (role && t("interview.role." + role.id)) ?? t("interview.assistant");
                const inventory = message.library_inventory;
                const citations = inventory
                  ? message.sources?.filter(({ kind }) => kind !== "library_summary")
                  : message.sources;
                const text = message.content
                  .split(/(?:^|\n)```study-blocks\s*(?:\n|$)/, 1)[0]
                  .trim();
                const modelName = message.model || message.trace?.model || "";
                const durationLabel = formatTrustDuration(
                  message.trace?.duration_ms ?? message.trace?.totalMs,
                );
                const cacheHitRate = message.trace?.prefix_cache?.cache_hit_rate;
                const cacheHitBadge =
                  typeof cacheHitRate === "number" && cacheHitRate > 0
                    ? ` · ${Math.round(cacheHitRate * 100)}% cached`
                    : "";
                const moreOpen = moreMenuMessageId === message.id;

                return (
                  <article
                    id={"study-message-" + message.id}
                    className="ia-chat-assistant"
                    key={message.id}
                    aria-label={roleTitle}
                  >
                    <header>
                      <span className="ia-chat-card-icon">
                        <KitIcon name="target" size={16} />
                      </span>
                      <strong>{roleTitle}</strong>
                      {message.status !== "generating" && (
                        <small
                          className="ia-chat-message-ref cp-tabular"
                          title={t("interview.message.reference")}
                        >
                          {`#${message.id}`}
                        </small>
                      )}
                    </header>

                    {message.status === "generating" && (
                      <div className="ia-chat-thinking">
                        <AIThinkingOrb
                          label={message.trace?.stage || t("interview.message.preparing")}
                          defaultAriaLabel={label("思考中", "Thinking")}
                        />
                        {message.trace?.live_tool_steps?.length ? (
                          <div className="cp-live-tools-strip" data-testid="live-tool-steps">
                            <span className="cp-live-tools-label">{label("自主调用：", "Tools:")}</span>
                            {message.trace.live_tool_steps.map((st, sIdx) => (
                              <span
                                key={`${st.tool}:${sIdx}`}
                                className={`cp-live-tool-pill is-${st.status}`}
                              >
                                {st.tool}
                                {typeof st.duration_ms === "number" ? ` · ${st.duration_ms}ms` : ""}
                              </span>
                            ))}
                          </div>
                        ) : null}
                      </div>
                    )}

                    {message.status === "completed" &&
                      Array.isArray((message.trace?.agent_react as { steps?: Array<{ tool: string; ok?: boolean }> } | undefined)?.steps) &&
                      ((message.trace?.agent_react as { steps?: Array<{ tool: string; ok?: boolean }> }).steps?.length ?? 0) > 0 && (
                        <div className="cp-live-tools-strip is-completed" data-testid="completed-tool-steps">
                          <span className="cp-live-tools-label">{label("已自主调用：", "Invoked:")}</span>
                          {((message.trace?.agent_react as { steps: Array<{ tool: string; ok?: boolean }> }).steps).map((st, sIdx) => (
                            <span
                              key={`${st.tool}:${sIdx}`}
                              className={`cp-live-tool-pill ${st.ok === false ? "is-failed" : "is-done"}`}
                            >
                              {st.tool}
                            </span>
                          ))}
                        </div>
                      )}

                    {text && (
                      <div className="ia-chat-prose">
                        {message.status === "generating" ? (
                          <p className="ia-chat-stream">{text}</p>
                        ) : (
                          <StudyMarkdown text={text} allowLinks={false} />
                        )}
                      </div>
                    )}

                    {inventory && (
                      <LibraryInventoryCard
                        inventory={inventory}
                        select={pickQuestion}
                        disabled={unavailable || busy || !!generating}
                      />
                    )}

                    {message.status === "completed" &&
                      !text &&
                      !message.tool_proposals?.length && (
                        <p>{message.blocks?.[0]?.summary || t("interview.message.empty")}</p>
                      )}

                    {message.status === "completed" && message.blocks?.length ? (
                      <TeachingLayoutComposer
                        messageId={message.id}
                        blocks={message.blocks}
                        sources={message.sources ?? []}
                        onRetest={(topic) => open("exam", topic)}
                      />
                    ) : null}

                    {message.status === "completed" && message.tool_proposals?.length ? (
                      <div className="cp-hitl-stack">
                        {message.tool_proposals.map((prop) => (
                          <ToolProposalCard
                            key={prop.invocation_id}
                            proposal={prop}
                            disabled={unavailable}
                            onUpdated={() => setMemoryRefreshKey((c) => c + 1)}
                          />
                        ))}
                      </div>
                    ) : null}

                    {message.status === "completed" && message.memory_events?.length ? (
                      <MemoryWritePill
                        events={message.memory_events}
                        onOpenMemory={() => openInspector("memory")}
                        onMutated={() => setMemoryRefreshKey((c) => c + 1)}
                      />
                    ) : null}

                    {(message.status === "failed" || message.status === "interrupted") && (
                      <div role="status">
                        {message.error_detail ? (
                          <ErrorNotice
                            error={message.error_detail}
                            compact
                            onRetry={
                              index === messages.length - 1 && !busy && !unavailable
                                ? () => void changeReply(message, "retry")
                                : undefined
                            }
                          />
                        ) : (
                          <>
                            <p>
                              {message.error ||
                                (message.status === "interrupted"
                                  ? t("interview.message.stopped")
                                  : t("interview.message.failed"))}
                            </p>
                            {index === messages.length - 1 && (
                              <button
                                type="button"
                                disabled={busy || unavailable}
                                onClick={() => void changeReply(message, "retry")}
                              >
                                {t("interview.message.retry")}
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    )}

                    {!!citations?.length && (
                      <details className="ia-chat-sources">
                        <summary>
                          {t("interview.message.sources", { count: citations.length })}
                        </summary>
                        <ul>
                          {citations.map((source, sourceIndex) => (
                            <li key={source.kind + ":" + source.id + ":" + sourceIndex}>
                              <strong>{source.label}</strong>
                              {source.text && <p>{source.text}</p>}
                            </li>
                          ))}
                        </ul>
                      </details>
                    )}

                    {intent &&
                      !(inventory && intent === "questions") &&
                      user &&
                      message.status !== "generating" && (
                        <div className="ia-chat-tools">
                          {renderPanel(
                            { intent, topic: user.content },
                            message.status === "completed" ? message : undefined,
                          )}
                        </div>
                      )}

                    {message.status !== "generating" && (
                      <footer className="ia-minimal-reply-footer">
                        <div className="ia-minimal-reply-actions">
                          {text && (
                            <button
                              type="button"
                              className="ia-minimal-action-btn"
                              onClick={() => void copyReplyText(message.id, text)}
                            >
                              <KitIcon name={copiedMessageId === message.id ? "check" : "clipboard"} size={13} />
                              <span>
                                {copiedMessageId === message.id
                                  ? label("已复制", "Copied")
                                  : label("复制", "Copy")}
                              </span>
                            </button>
                          )}
                          {text && !message.workflow && message.status === "completed" && sessionId && (
                            <SaveNote sessionId={sessionId} messageId={message.id} />
                          )}
                          {message.status === "completed" && sessionId && (
                            <MessageFeedbackBar
                              sessionId={sessionId}
                              messageId={message.id}
                              initial={message.feedback ?? null}
                              english={english}
                              renderVoiceTrigger={(onText) => (
                                <HoldToTalkButton
                                  variant="compact"
                                  english={english}
                                  onTranscript={onText}
                                  testId={`feedback-voice-${message.id}`}
                                />
                              )}
                            />
                          )}
                          <div className="ia-minimal-more-wrap">
                            <button
                              type="button"
                              className="ia-minimal-action-btn"
                              aria-expanded={moreOpen}
                              aria-label={label("更多操作", "More actions")}
                              onClick={() =>
                                setMoreMenuMessageId((cur) =>
                                  cur === message.id ? null : message.id,
                                )
                              }
                            >
                              <span>{label("更多 ···", "More ···")}</span>
                            </button>
                            {moreOpen && (
                              <div className="ia-minimal-more-menu" role="menu">
                                <button
                                  type="button"
                                  role="menuitem"
                                  onClick={() => {
                                    setMoreMenuMessageId(null);
                                    openInspector("trace", message.id);
                                  }}
                                >
                                  {label("执行轨迹", "Execution trace")}
                                </button>
                                <button
                                  type="button"
                                  role="menuitem"
                                  onClick={() => {
                                    setMoreMenuMessageId(null);
                                    openInspector("reference", message.id);
                                  }}
                                >
                                  {label("完整解析", "Full reference")}
                                </button>
                                {text && !message.workflow && message.status === "completed" && sessionId && (
                                  <>
                                    <button
                                      type="button"
                                      role="menuitem"
                                      onClick={() => {
                                        setMoreMenuMessageId(null);
                                        open("practice", undefined, message.id);
                                      }}
                                    >
                                      {t("interview.message.practice")}
                                    </button>
                                    <button
                                      type="button"
                                      role="menuitem"
                                      onClick={() => {
                                        setMoreMenuMessageId(null);
                                        open("quiz", undefined, message.id);
                                      }}
                                    >
                                      {t("interview.message.quiz")}
                                    </button>
                                  </>
                                )}
                              </div>
                            )}
                          </div>
                        </div>
                        <button
                          type="button"
                          className="ia-minimal-reply-meta cp-tabular"
                          onClick={() => openInspector("trace", message.id)}
                          title={label("查看执行轨迹", "Inspect execution trace")}
                        >
                          {modelName || roleTitle}
                          {durationLabel ? ` · ${durationLabel}` : ""}
                          {cacheHitBadge}
                        </button>
                      </footer>
                    )}
                  </article>
                );
              })}

              {sessionId &&
                activeStaging?.items?.length &&
                latest &&
                !generating &&
                !unavailable &&
                !activeStaging.committed_at ? (
                <div className="cp-guided-step-bar" data-testid="guided-import-action-bar">
                  {(() => {
                    const items = activeStaging.items;
                    const curIdx = Math.max(0, Math.min(items.length - 1, activeStaging.active_index ?? 0));
                    const curItem = items[curIdx];
                    const nextIdx = items.findIndex((it, idx) => idx > curIdx && it.teach_status !== "covered");
                    const selectedCount = items.filter((it) => it.selected_to_save && !it.saved_question_id).length;
                    return (
                      <>
                        {nextIdx >= 0 ? (
                          <button
                            type="button"
                            className="cp-guided-action-btn is-primary"
                            disabled={busy}
                            onClick={() => void handleAdvanceImportQuestion()}
                          >
                            {label(
                              `继续讲第 ${items[nextIdx].order_no} 题 →`,
                              `Next: Question ${items[nextIdx].order_no} →`,
                            )}
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="cp-guided-action-btn is-primary"
                            disabled={busy}
                            onClick={() => void handleOpenCommitCard()}
                          >
                            {label("全部讲完 · 勾选入库 →", "All covered · Save to Bank →")}
                          </button>
                        )}
                        {curItem && !curItem.saved_question_id && (
                          <button
                            type="button"
                            className={`cp-guided-action-btn${curItem.selected_to_save ? " is-selected" : ""}`}
                            disabled={busy}
                            onClick={() => void handleToggleSelectCurrentImport()}
                          >
                            {curItem.selected_to_save
                              ? label(`✓ 第 ${curItem.order_no} 题已待入库`, `✓ Q${curItem.order_no} queued`)
                              : label(`+ 勾选第 ${curItem.order_no} 题入库`, `+ Queue Q${curItem.order_no}`)}
                          </button>
                        )}
                        {curItem && (
                          <button
                            type="button"
                            className="cp-guided-action-btn"
                            disabled={busy}
                            onClick={() => {
                              put(
                                english
                                  ? `Let me try answering Question ${curItem.order_no} ("${curItem.title}"): `
                                  : `我来试答第 ${curItem.order_no} 题（${curItem.title}）：`,
                              );
                              composerTextareaRef.current?.focus?.();
                            }}
                          >
                            {label("我来试答这题", "Try answering")}
                          </button>
                        )}
                        <button
                          type="button"
                          className="cp-guided-action-btn"
                          disabled={busy}
                          onClick={() => void handleOpenCommitCard()}
                        >
                          {label(`勾选入库确认 (${selectedCount})`, `Review & Save (${selectedCount})`)}
                        </button>
                      </>
                    );
                  })()}
                </div>
              ) : null}

              {sessionId &&
                activeStaging?.items?.length &&
                (commitCardOpen || activeStaging.show_commit_card) ? (
                <InChatBankCommitCard
                  sessionId={sessionId}
                  staging={activeStaging}
                  onUpdated={(next) => {
                    setStagingOverride(next);
                    void refresh().catch(() => {});
                  }}
                  onStartExam={(topic) => open("exam", topic)}
                  onDismiss={() => {
                    setCommitCardOpen(false);
                    void patchImportStaging({ show_commit_card: false }).catch(() => {});
                  }}
                />
              ) : null}

              {sessionTasks.length > 0 && (
                <div className="ia-chat-live-tasks" data-testid="chat-live-exam-tasks">
                  {sessionTasks.map((task) => (
                    <InlineExamTaskCard
                      key={task.id}
                      task={task}
                      compact={Boolean(chatTaskBindings[task.id]?.compact)}
                      onToggleCompact={(next) =>
                        setTaskCompactInChat(task.id, next, { sessionId })
                      }
                    />
                  ))}
                </div>
              )}

              {activeHandoffTasks.length > 0 && (
                <div className="ia-chat-handoff-notices">
                  {activeHandoffTasks.map((task) => (
                    <div
                      key={`handoff:${task.id}`}
                      className="cp-bg-handoff-notice"
                      role="status"
                      data-testid="exam-background-handoff-notice"
                    >
                      <span className="cp-bg-handoff-notice-text">
                        <KitIcon name="sparkles" size={14} />
                        <span>
                          {label(
                            `组卷任务「${task.title}」已转入后台继续，完成后将在消息中心与本对话通知你，你可以继续正常提问。`,
                            `Exam task "${task.title}" moved to background. You'll be notified here and in Task Center when ready.`,
                          )}
                        </span>
                      </span>
                      <button
                        type="button"
                        className="cp-task-link-btn is-accent"
                        onClick={() => openTaskCenter("active", task.id)}
                      >
                        {label("查看思考流 ↗", "View trace ↗")}
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {!mockGuideRun && showMockIntro && mockGuideElement}

              {question && (
                <AnswerQuestion
                  key={question.id}
                  question={question}
                  disabled={busy || !!generating || unavailable}
                  submit={async (answer) => {
                    const ok = await sendMessage(
                      "请按这道题评价我的作答，指出正确处、缺失项和原因。\n\n题目：" +
                        question.title +
                        "\n\n我的作答：" +
                        answer,
                      "interviewer",
                      { questionId: question.id },
                    );
                    if (ok && active.current) {
                      setQuestion(undefined);
                      removeQuery("question");
                    }
                    return ok;
                  }}
                />
              )}

              {visiblePanel && (
                <div className="ia-chat-tools">
                  {renderPanel(visiblePanel)}
                  <button
                    type="button"
                    className="ia-chat-dismiss"
                    onClick={() => {
                      setPanel(undefined);
                      removeQuery("kind");
                    }}
                  >
                    {t("interview.panel.dismiss")}
                  </button>
                </div>
              )}

              {reports.map((id) => (
                <ReportCard
                  key={id}
                  id={id}
                  close={() => {
                    setHiddenReports((current) => [...current, id]);
                    if (id === report) removeQuery("report");
                  }}
                />
              ))}

              {params.has("report") && !report && (
                <p role="alert">{t("interview.report.invalid")}</p>
              )}
              {error && <ErrorNotice error={error} />}
            </div>
          </div>

          <Composer
            input={input}
            put={put}
            role={selectedRole}
            selectRole={showRole}
            palette={palette}
            togglePalette={(visible) => {
              setPalette(visible);
              if (!visible) removeQuery("palette");
            }}
            start={(id) => void start(id)}
            open={open}
            disabled={busy || unavailable}
            running={!!generating}
            status={
              uploadingImport
                ? label("正在解析面经资料…", "Parsing interview materials…")
                : busy
                  ? t("interview.saving")
                  : undefined
            }
            send={() => void send()}
            attachments={pendingFiles}
            onAddFiles={handleAddFiles}
            onRemoveFile={handleRemoveFile}
            fileInputRef={composerFileInputRef}
            interrupt={() => {
              if (generating) void changeReply(generating, "interrupt");
            }}
            mode={composerMode}
            onModeChange={handleModeChange}
            pressure={pressure}
            inspectorOpen={inspectorOpen}
            inspectorTab={inspectorTab}
            onTogglePressure={() => toggleInspectorTab("pressure")}
            onOpenMemory={() => toggleInspectorTab("memory")}
            examActive={visiblePanel?.intent === "exam"}
            onToggleExam={() => {
              if (visiblePanel?.intent === "exam") setPanel(undefined);
              else open("exam");
            }}
            onStartMock={() => handleModeChange("mock")}
            placeholderOverride={
              hasActiveExamTask
                ? label(
                    "组卷正在后台流式生成，你随时可以继续发消息聊其他问题…",
                    "Exam is streaming in the background — feel free to keep asking questions…",
                  )
                : activeExamFocus
                  ? label(
                      activeExamFocus.orderNo
                        ? `针对考试 #${activeExamFocus.examId} 第 ${activeExamFocus.orderNo} 题继续追问，或按住说话…`
                        : `直接问整场考试 #${activeExamFocus.examId} 的复盘问题，或点击左侧任意题目精讲…`,
                      activeExamFocus.orderNo
                        ? `Ask follow-ups on Exam #${activeExamFocus.examId} Q#${activeExamFocus.orderNo}, or hold to talk…`
                        : `Ask about Exam #${activeExamFocus.examId}, or click any question on the left…`,
                    )
                  : undefined
            }
            activeExamFocus={activeExamFocus}
            onClearExamFocus={
              activeExamFocus
                ? () => {
                    if (activeExamFocus.orderNo != null) {
                      setActiveExamFocus({
                        examId: activeExamFocus.examId,
                        examTitle: activeExamFocus.examTitle,
                        orderNo: null,
                        questionTitle: null,
                        rubricCriterion: null,
                      });
                    } else {
                      setActiveExamFocus(null);
                    }
                  }
                : undefined
            }
            mockMode={
              isMockAnswerActive && run
                ? {
                    active: true,
                    stageIndex: mockStageIndex,
                    totalStages: run.steps.length || 6,
                    stageName: mockStageName,
                    draftSaved: Boolean(input.trim()),
                    submitLabel: mockCanReanswerSameStage
                      ? label("补充回答", "Submit follow-up")
                      : label("提交回答", "Submit answer"),
                  }
                : undefined
            }
            textareaRef={composerTextareaRef}
          />
        </div>

        <ContextInspector
          open={inspectorOpen}
          tab={inspectorTab}
          onTabChange={setInspectorTab}
          onClose={closeInspector}
          sources={latest?.sources ?? []}
          memoryRefreshKey={memoryRefreshKey}
          pendingMemoryCount={pendingMemoryCount}
          onPendingCountChange={setPendingMemoryCount}
          inspectedMessage={inspectedMessage}
          pressure={pressure}
          onPressureChange={updatePressure}
          interruptEnabled={interruptEnabled}
          onInterruptEnabledChange={updateInterruptEnabled}
        />
      </div>
    </section>
  );
}

export default function ChatWorkspace(props: Props) {
  const { sessionId: raw } = useParams();
  const sessionId = positiveId(raw);
  return (
    <Conversation
      key={getWorkspace() + ":" + (raw ?? "new")}
      {...props}
      sessionId={sessionId}
      invalidId={!!raw && !sessionId}
    />
  );
}
