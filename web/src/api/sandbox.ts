import { api } from './client';

export type SandboxExecStatus =
  | 'passed'
  | 'failed'
  | 'no_test_cases'
  | 'timeout'
  | 'resource_exceeded'
  | 'security_blocked'
  | 'unavailable'
  | 'error';

export interface CodeTestCase {
  name?: string;
  input_code?: string;
  stdin?: string;
  expected_stdout?: string | null;
  assert_expr?: string | null;
}

export interface SandboxTestCaseResult {
  name: string;
  passed: boolean;
  stdout?: string;
  stderr?: string;
  expected_stdout?: string | null;
  error?: string | null;
  elapsed_ms?: number;
}

export interface SandboxStatusResponse {
  enabled: boolean;
  docker_available: boolean;
  transport: string;
  server_version: string | null;
  image: string;
  image_available: boolean;
  warm_pool_size: number;
  pool_ready: number;
  security_flags: string[];
}

export interface RunExamCodeRequest {
  code: string;
  language?: 'python';
  stdin?: string | null;
  test_cases?: CodeTestCase[] | null;
  timeout_seconds?: number | null;
}

export interface RunExamCodeResponse {
  ok: boolean;
  status: SandboxExecStatus;
  sandbox_status: string;
  has_test_cases: boolean;
  exit_code: number | null;
  stdout: string;
  stderr: string;
  duration_ms: number;
  acquire_ms: number;
  exec_mode: 'cold' | 'warm_pool';
  cleaned_up: boolean;
  passed_count: number;
  total_count: number;
  test_results: SandboxTestCaseResult[];
}

export interface SandboxVerifyRequest {
  purpose: 'snippet_verify' | 'readonly_unittest';
  language?: 'python';
  code: string;
  test_cases?: CodeTestCase[];
  read_only_files?: Record<string, string> | null;
  timeout_seconds?: number | null;
  stdin?: string | null;
}

export interface SandboxVerifyResponse {
  ok: boolean;
  status: SandboxExecStatus;
  exit_code: number | null;
  stdout: string;
  stderr: string;
  duration_ms: number;
  acquire_ms: number;
  exec_mode: 'cold' | 'warm_pool';
  container_name: string | null;
  cleaned_up: boolean;
  passed_count: number;
  total_count: number;
  test_results: SandboxTestCaseResult[];
  docker_args_audit: string[];
}

export const sandboxApi = {
  getStatus: (signal?: AbortSignal) =>
    api.get<SandboxStatusResponse>('/sandbox/status', signal),

  runExamQuestionCode: (
    examId: number,
    orderNo: number,
    body: RunExamCodeRequest,
  ) =>
    api.post<RunExamCodeResponse>(
      `/exams/${examId}/questions/${orderNo}/run-code`,
      {
        language: 'python',
        ...body,
      },
    ),

  verify: (body: SandboxVerifyRequest) =>
    api.post<SandboxVerifyResponse>('/sandbox/verify', {
      language: 'python',
      ...body,
    }),
};
