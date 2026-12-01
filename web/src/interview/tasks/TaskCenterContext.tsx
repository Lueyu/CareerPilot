import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useNavigate } from "react-router-dom";
import {
  api,
  cancelTask,
  getWorkspace,
  listTasks,
  normalizeError,
  readTaskStream,
  retryTask,
  startLiveExamTask,
  subscribeApiErrors,
  workspaceStorageKey,
  type ApiErrorMeta,
  type BackgroundTaskItem,
  type CreateLiveExamTaskPayload,
  type StructuredError,
} from "../../api/client";
import { examHref } from "../exam/examState";

export type TaskCenterTab = "all" | "active" | "errors";

export interface WorkspaceErrorRecord {
  id: string;
  timestamp: string;
  unread: boolean;
  path?: string;
  method?: string;
  taskId?: string;
  error: StructuredError;
}

export interface ChatTaskBinding {
  sessionKey: string;
  compact: boolean;
  handoffNotice: boolean;
}

export interface TaskCenterContextValue {
  tasks: BackgroundTaskItem[];
  concurrency: { active: number; limit: number };
  errors: WorkspaceErrorRecord[];
  activeCount: number;
  unreadErrorCount: number;
  loading: boolean;
  drawerOpen: boolean;
  drawerTab: TaskCenterTab;
  selectedTaskId: string | null;
  selectedTask: BackgroundTaskItem | null;
  errorModalError: StructuredError | null;
  chatTaskBindings: Record<string, ChatTaskBinding>;
  bindTaskToChat: (taskId: string, sessionId?: number) => void;
  setTaskCompactInChat: (
    taskId: string,
    compact: boolean,
    options?: { sessionId?: number; handoffNotice?: boolean },
  ) => void;
  rebindUnscopedTasks: (newSessionId: number) => void;
  openDrawer: (tab?: TaskCenterTab, taskId?: string | null) => void;
  closeDrawer: () => void;
  setDrawerTab: (tab: TaskCenterTab) => void;
  selectTask: (taskId: string | null) => void;
  refresh: () => Promise<void>;
  launchLiveExamTask: (payload: CreateLiveExamTaskPayload) => Promise<BackgroundTaskItem>;
  cancelTaskById: (taskId: string) => Promise<BackgroundTaskItem | null>;
  retryTaskById: (taskId: string) => Promise<BackgroundTaskItem | null>;
  fallbackToAuditedBank: (task: BackgroundTaskItem) => Promise<number | null>;
  reportError: (error: StructuredError, meta?: ApiErrorMeta & { taskId?: string }) => void;
  clearErrors: () => void;
  markAllRead: () => void;
  openErrorDetail: (error: StructuredError) => void;
  closeErrorDetail: () => void;
}

const MAX_ERROR_RECORDS = 50;

function readStoredErrors(key: string): WorkspaceErrorRecord[] {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (item): item is WorkspaceErrorRecord =>
          Boolean(item) &&
          typeof item === "object" &&
          typeof item.id === "string" &&
          Boolean(item.error) &&
          typeof item.error.code === "string",
      )
      .slice(0, MAX_ERROR_RECORDS);
  } catch {
    return [];
  }
}

function writeStoredErrors(key: string, items: WorkspaceErrorRecord[]): void {
  try {
    localStorage.setItem(key, JSON.stringify(items.slice(0, MAX_ERROR_RECORDS)));
  } catch {
    /* Storage optional in private mode / tests */
  }
}

function isActiveStatus(status: string): boolean {
  return status === "queued" || status === "running";
}

function upsertTask(list: BackgroundTaskItem[], next: BackgroundTaskItem): BackgroundTaskItem[] {
  const idx = list.findIndex((item) => item.id === next.id);
  const merged = idx >= 0 ? list.map((item, i) => (i === idx ? next : item)) : [next, ...list];
  const active = merged.filter((t) => isActiveStatus(t.status));
  const inactive = merged.filter((t) => !isActiveStatus(t.status));
  return [...active, ...inactive];
}

const FALLBACK_CONTEXT: TaskCenterContextValue = {
  tasks: [],
  concurrency: { active: 0, limit: 3 },
  errors: [],
  activeCount: 0,
  unreadErrorCount: 0,
  loading: false,
  drawerOpen: false,
  drawerTab: "all",
  selectedTaskId: null,
  selectedTask: null,
  errorModalError: null,
  chatTaskBindings: {},
  bindTaskToChat: () => {},
  setTaskCompactInChat: () => {},
  rebindUnscopedTasks: () => {},
  openDrawer: () => {},
  closeDrawer: () => {},
  setDrawerTab: () => {},
  selectTask: () => {},
  refresh: async () => {},
  launchLiveExamTask: (payload) => startLiveExamTask(payload),
  cancelTaskById: async (taskId) => cancelTask(taskId),
  retryTaskById: async (taskId) => retryTask(taskId),
  fallbackToAuditedBank: async () => null,
  reportError: () => {},
  clearErrors: () => {},
  markAllRead: () => {},
  openErrorDetail: () => {},
  closeErrorDetail: () => {},
};

const TaskCenterContext = createContext<TaskCenterContextValue | null>(null);

export function TaskCenterProvider({ children }: { children: ReactNode }) {
  const workspace = getWorkspace();
  const errorStorageKey = workspaceStorageKey("cp-error-history");
  const navigate = useNavigate();

  const [tasks, setTasks] = useState<BackgroundTaskItem[]>([]);
  const [concurrency, setConcurrency] = useState<{ active: number; limit: number }>({
    active: 0,
    limit: 3,
  });
  const [errors, setErrors] = useState<WorkspaceErrorRecord[]>(() =>
    readStoredErrors(errorStorageKey),
  );
  const [loading, setLoading] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerTab, setDrawerTab] = useState<TaskCenterTab>("all");
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [errorModalError, setErrorModalError] = useState<StructuredError | null>(null);
  const [chatTaskBindings, setChatTaskBindings] = useState<Record<string, ChatTaskBinding>>({});

  const streamsRef = useRef<Map<string, AbortController>>(new Map());
  const mountedRef = useRef(true);
  const recordedTaskErrorsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      for (const controller of streamsRef.current.values()) {
        controller.abort();
      }
      streamsRef.current.clear();
    };
  }, []);

  // Reload error history when workspace changes
  useEffect(() => {
    setErrors(readStoredErrors(errorStorageKey));
    setTasks([]);
    setConcurrency({ active: 0, limit: 3 });
    setSelectedTaskId(null);
    setChatTaskBindings({});
    recordedTaskErrorsRef.current.clear();
    for (const controller of streamsRef.current.values()) {
      controller.abort();
    }
    streamsRef.current.clear();
  }, [workspace, errorStorageKey]);

  const reportError = useCallback(
    (error: StructuredError, meta?: ApiErrorMeta & { taskId?: string }) => {
      if (!error || !error.code) return;
      setErrors((prev) => {
        const now = Date.now();
        const duplicate = prev.find((item) => {
          const sameReq = Boolean(error.request_id && item.error.request_id === error.request_id);
          const recentSame =
            item.error.code === error.code &&
            item.error.message === error.message &&
            now - Date.parse(item.timestamp) < 2500;
          return sameReq || recentSame;
        });
        if (duplicate) return prev;
        const record: WorkspaceErrorRecord = {
          id: `err_${now}_${Math.random().toString(36).slice(2, 8)}`,
          timestamp: new Date(now).toISOString(),
          unread: true,
          path: meta?.path,
          method: meta?.method,
          taskId: meta?.taskId,
          error,
        };
        const next = [record, ...prev].slice(0, MAX_ERROR_RECORDS);
        writeStoredErrors(errorStorageKey, next);
        return next;
      });
    },
    [errorStorageKey],
  );

  // Subscribe to global API structured error bus
  useEffect(() => {
    return subscribeApiErrors((error, meta) => {
      if (!mountedRef.current) return;
      reportError(error, meta);
    });
  }, [reportError]);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const data = await listTasks(40);
      if (!mountedRef.current) return;
      const incoming = Array.isArray(data?.tasks) ? data.tasks : [];
      setTasks(incoming);
      setConcurrency(
        data?.concurrency ?? {
          active: incoming.filter((t) => t.source === "background_task" && isActiveStatus(t.status))
            .length,
          limit: 3,
        },
      );
    } catch {
      /* Initial/background poll errors stay non-blocking */
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [workspace, refresh]);

  // Maintain live SSE subscriptions for all active background_task entries
  const activeStreamKey = useMemo(
    () =>
      tasks
        .filter((t) => t.source === "background_task" && isActiveStatus(t.status))
        .map((t) => t.id)
        .sort()
        .join(","),
    [tasks],
  );

  useEffect(() => {
    const activeIds = new Set(activeStreamKey ? activeStreamKey.split(",") : []);

    // Stop streams for tasks that are no longer active
    for (const [taskId, controller] of streamsRef.current.entries()) {
      if (!activeIds.has(taskId)) {
        controller.abort();
        streamsRef.current.delete(taskId);
      }
    }

    // Start streams for newly active tasks
    for (const taskId of activeIds) {
      if (streamsRef.current.has(taskId)) continue;
      const controller = new AbortController();
      streamsRef.current.set(taskId, controller);

      void (async () => {
        try {
          await readTaskStream(taskId, controller.signal, (snapshot) => {
            if (!mountedRef.current) return;
            setTasks((prev) => upsertTask(prev, snapshot));
            if (
              snapshot.status === "failed" &&
              snapshot.error_detail &&
              !recordedTaskErrorsRef.current.has(snapshot.id)
            ) {
              recordedTaskErrorsRef.current.add(snapshot.id);
              reportError(snapshot.error_detail, {
                path: `/tasks/${snapshot.id}`,
                method: "GET",
                taskId: snapshot.id,
              });
            }
            if (!isActiveStatus(snapshot.status)) {
              setConcurrency((prev) => ({
                ...prev,
                active: Math.max(0, prev.active - 1),
              }));
              void refresh();
            }
          });
        } catch {
          /* Stream aborted or transient drop; next refresh reconciles DB snapshot */
        } finally {
          if (streamsRef.current.get(taskId) === controller) {
            streamsRef.current.delete(taskId);
          }
        }
      })();
    }
  }, [activeStreamKey, refresh, reportError]);

  // Also refresh periodic lightweight poll when non-SSE aggregated tasks (scoring / podcast / analysis) are active
  const hasAggregatedActive = useMemo(
    () => tasks.some((t) => t.source !== "background_task" && isActiveStatus(t.status)),
    [tasks],
  );
  useEffect(() => {
    if (!hasAggregatedActive) return;
    const timer = setInterval(() => {
      void refresh();
    }, 6000);
    return () => clearInterval(timer);
  }, [hasAggregatedActive, refresh]);

  const markAllRead = useCallback(() => {
    setErrors((prev) => {
      if (!prev.some((item) => item.unread)) return prev;
      const next = prev.map((item) => (item.unread ? { ...item, unread: false } : item));
      writeStoredErrors(errorStorageKey, next);
      return next;
    });
  }, [errorStorageKey]);

  const openDrawer = useCallback(
    (tab?: TaskCenterTab, taskId?: string | null) => {
      if (tab) setDrawerTab(tab);
      if (taskId !== undefined) setSelectedTaskId(taskId);
      setDrawerOpen(true);
      markAllRead();
      void refresh();
    },
    [markAllRead, refresh],
  );

  const closeDrawer = useCallback(() => {
    setDrawerOpen(false);
    setSelectedTaskId(null);
  }, []);

  const launchLiveExamTask = useCallback(
    async (payload: CreateLiveExamTaskPayload): Promise<BackgroundTaskItem> => {
      const created = await startLiveExamTask(payload);
      if (mountedRef.current) {
        setTasks((prev) => upsertTask(prev, created));
        setConcurrency((prev) => ({
          ...prev,
          active: Math.min(prev.limit, prev.active + 1),
        }));
      }
      return created;
    },
    [],
  );

  const cancelTaskById = useCallback(
    async (taskId: string): Promise<BackgroundTaskItem | null> => {
      try {
        const updated = await cancelTask(taskId);
        if (mountedRef.current) {
          setTasks((prev) => upsertTask(prev, updated));
          void refresh();
        }
        return updated;
      } catch {
        return null;
      }
    },
    [refresh],
  );

  const retryTaskById = useCallback(
    async (taskId: string): Promise<BackgroundTaskItem | null> => {
      try {
        const spawned = await retryTask(taskId);
        if (mountedRef.current) {
          setTasks((prev) => upsertTask(prev, spawned));
          setSelectedTaskId((current) => (current === taskId ? spawned.id : current));
          void refresh();
        }
        return spawned;
      } catch {
        return null;
      }
    },
    [refresh],
  );

  const fallbackToAuditedBank = useCallback(
    async (task: BackgroundTaskItem): Promise<number | null> => {
      const cfg = (task.config || {}) as Record<string, unknown>;
      const ia = ((cfg.interview_agent as Record<string, unknown>) || {}) as Record<
        string,
        unknown
      >;
      const targetCount = Math.max(
        1,
        Math.min(10, Number(cfg.question_count || task.target_count || 4)),
      );
      const durationMinutes = Number(cfg.duration_minutes || ia.duration_minutes || 20);
      const mode = ia.mode === "practice" ? "practice" : "test";
      const topic = typeof ia.topic === "string" ? ia.topic : "";
      const difficulty = typeof ia.difficulty === "number" ? ia.difficulty : null;
      const originSessionId =
        typeof ia.origin_session_id === "number"
          ? ia.origin_session_id
          : task.origin_session_id ?? null;

      try {
        const attempt = await api.post<{ id: number; status: string }>("/exams", {
          kind: "bank_exam",
          idempotency_key:
            typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
              ? crypto.randomUUID()
              : `bank-${Date.now()}-${Math.random().toString(36).slice(2)}`,
          question_count: targetCount,
          duration_minutes: durationMinutes,
          interview_agent: {
            mode,
            source: "bank",
            question_types: ["single_choice", "open"],
            duration_minutes: durationMinutes,
            difficulty,
            origin_session_id: originSessionId,
            topic,
          },
        });
        closeDrawer();
        navigate(examHref(attempt.id, attempt.status !== "ACTIVE"));
        return attempt.id;
      } catch (err) {
        reportError(normalizeError(err));
        return null;
      }
    },
    [closeDrawer, navigate, reportError],
  );

  const bindTaskToChat = useCallback((taskId: string, sessionId?: number) => {
    const sessionKey = sessionId != null ? String(sessionId) : "new";
    setChatTaskBindings((prev) => ({
      ...prev,
      [taskId]: {
        sessionKey,
        compact: false,
        handoffNotice: false,
      },
    }));
  }, []);

  const setTaskCompactInChat = useCallback(
    (
      taskId: string,
      compact: boolean,
      options?: { sessionId?: number; handoffNotice?: boolean },
    ) => {
      setChatTaskBindings((prev) => {
        const existing = prev[taskId];
        const fallbackKey = options?.sessionId != null ? String(options.sessionId) : "new";
        return {
          ...prev,
          [taskId]: {
            sessionKey: existing?.sessionKey ?? fallbackKey,
            compact,
            handoffNotice:
              options?.handoffNotice !== undefined
                ? options.handoffNotice
                : (existing?.handoffNotice ?? false),
          },
        };
      });
    },
    [],
  );

  const rebindUnscopedTasks = useCallback((newSessionId: number) => {
    const targetKey = String(newSessionId);
    setChatTaskBindings((prev) => {
      let changed = false;
      const next: Record<string, ChatTaskBinding> = {};
      for (const [tid, binding] of Object.entries(prev)) {
        if (binding.sessionKey === "new") {
          next[tid] = { ...binding, sessionKey: targetKey };
          changed = true;
        } else {
          next[tid] = binding;
        }
      }
      return changed ? next : prev;
    });
  }, []);

  const clearErrors = useCallback(() => {
    setErrors([]);
    writeStoredErrors(errorStorageKey, []);
  }, [errorStorageKey]);

  const activeCount = useMemo(
    () => tasks.filter((t) => isActiveStatus(t.status)).length,
    [tasks],
  );
  const unreadErrorCount = useMemo(
    () => errors.filter((item) => item.unread).length,
    [errors],
  );
  const selectedTask = useMemo(
    () => (selectedTaskId ? tasks.find((t) => t.id === selectedTaskId) ?? null : null),
    [tasks, selectedTaskId],
  );

  const value = useMemo<TaskCenterContextValue>(
    () => ({
      tasks,
      concurrency,
      errors,
      activeCount,
      unreadErrorCount,
      loading,
      drawerOpen,
      drawerTab,
      selectedTaskId,
      selectedTask,
      errorModalError,
      chatTaskBindings,
      bindTaskToChat,
      setTaskCompactInChat,
      rebindUnscopedTasks,
      openDrawer,
      closeDrawer,
      setDrawerTab,
      selectTask: setSelectedTaskId,
      refresh,
      launchLiveExamTask,
      cancelTaskById,
      retryTaskById,
      fallbackToAuditedBank,
      reportError,
      clearErrors,
      markAllRead,
      openErrorDetail: setErrorModalError,
      closeErrorDetail: () => setErrorModalError(null),
    }),
    [
      tasks,
      concurrency,
      errors,
      activeCount,
      unreadErrorCount,
      loading,
      drawerOpen,
      drawerTab,
      selectedTaskId,
      selectedTask,
      errorModalError,
      chatTaskBindings,
      bindTaskToChat,
      setTaskCompactInChat,
      rebindUnscopedTasks,
      openDrawer,
      closeDrawer,
      refresh,
      launchLiveExamTask,
      cancelTaskById,
      retryTaskById,
      fallbackToAuditedBank,
      reportError,
      clearErrors,
      markAllRead,
    ],
  );

  return <TaskCenterContext.Provider value={value}>{children}</TaskCenterContext.Provider>;
}

export function useTaskCenter(): TaskCenterContextValue {
  const ctx = useContext(TaskCenterContext);
  return ctx ?? FALLBACK_CONTEXT;
}
