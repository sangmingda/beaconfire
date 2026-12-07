import { ApiError, type Page } from './types';

export type QueryValue = string | number | boolean | null | undefined;
export type ApiCallOptions = { client?: boolean; timeoutMs?: number; idempotencyKey?: string };

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE ?? 'http://127.0.0.1:8000/api/v1').replace(/\/$/, '');
const WORKSPACE_ID = (process.env.NEXT_PUBLIC_WORKSPACE_ID ?? '').trim();
const READ_TIMEOUT = 10_000;
const WRITE_TIMEOUT = 60_000;
const NETWORK_MESSAGE = '网络异常，请确认后端服务已在 8000 端口运行';

type Envelope = {
  code: number;
  message: string;
  data: unknown;
  request_id: string;
  detail?: Record<string, unknown>;
};

function uid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  return `rid-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

/**
 * 生成幂等键。请求头 Idempotency-Key 与请求体里的 idempotency_key 必须同值，
 * 所以调用方要用同一个返回值填两处（后端两者都校验）。
 */
export function newIdempotencyKey(): string {
  return uid();
}

function buildUrl(path: string, params?: Record<string, QueryValue>, client = false): string {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined && value !== null && value !== '') qs.set(key, String(value));
  }
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return client ? `/api/v1${path}${suffix}` : `${API_BASE}${path}${suffix}`;
}

function buildHeaders(write: boolean, idempotencyKey?: string): Record<string, string> {
  const headers: Record<string, string> = { Accept: 'application/json', 'X-Request-Id': uid() };
  if (WORKSPACE_ID) headers['X-Workspace-Id'] = WORKSPACE_ID;
  if (write) {
    headers['Content-Type'] = 'application/json';
    headers['Idempotency-Key'] = idempotencyKey ?? uid();
  }
  return headers;
}

function asEnvelope(raw: unknown): Envelope | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const obj = raw as Record<string, unknown>;
  if (typeof obj.code !== 'number' || !('data' in obj)) return null;
  const detail = obj.detail;
  return {
    code: obj.code,
    message: typeof obj.message === 'string' ? obj.message : '',
    data: obj.data,
    request_id: typeof obj.request_id === 'string' ? obj.request_id : '',
    detail:
      typeof detail === 'object' && detail !== null && !Array.isArray(detail)
        ? (detail as Record<string, unknown>)
        : undefined,
  };
}

async function once<T>(
  method: 'GET' | 'POST' | 'PATCH',
  url: string,
  headers: Record<string, string>,
  body: unknown,
  timeoutMs: number,
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
      cache: typeof window === 'undefined' ? 'no-store' : 'default',
      credentials: 'same-origin',
    });
    const headerId = res.headers.get('x-request-id') ?? undefined;
    const text = await res.text();
    let raw: unknown = null;
    if (text) {
      try {
        raw = JSON.parse(text);
      } catch {
        throw new ApiError(-3, '响应格式异常', undefined, headerId, res.status);
      }
    }
    const env = asEnvelope(raw);
    if (!env) {
      if (!res.ok) throw new ApiError(-1, `HTTP ${res.status}`, undefined, headerId, res.status);
      throw new ApiError(-3, '响应格式异常', undefined, headerId, res.status);
    }
    const requestId = env.request_id || headerId;
    if (env.code !== 0) {
      throw new ApiError(env.code, env.message || `请求失败（${env.code}）`, env.detail, requestId, res.status);
    }
    if (env.data === null || env.data === undefined) {
      throw new ApiError(-3, '响应格式异常：data 为空', env.detail, requestId, res.status);
    }
    return env.data as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(-2, NETWORK_MESSAGE);
  } finally {
    clearTimeout(timer);
  }
}

async function request<T>(
  method: 'GET' | 'POST' | 'PATCH',
  path: string,
  opts: { params?: Record<string, QueryValue>; body?: unknown; call?: ApiCallOptions; read: boolean },
): Promise<T> {
  const call = opts.call ?? {};
  const client = call.client === true || typeof window !== 'undefined';
  const url = buildUrl(path, opts.params, client);
  const headers = buildHeaders(!opts.read, call.idempotencyKey);
  const timeout = call.timeoutMs ?? (opts.read ? READ_TIMEOUT : WRITE_TIMEOUT);
  const attempts = opts.read ? 3 : 1;
  let last: ApiError | null = null;

  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      return await once<T>(method, url, headers, opts.body, timeout);
    } catch (error) {
      const err = error instanceof ApiError ? error : new ApiError(-2, NETWORK_MESSAGE);
      last = err;
      const status = err.http_status ?? 0;
      const retriable = err.code === -2 || (err.code === -1 && (status === 502 || status === 503 || status === 504));
      if (!retriable || attempt === attempts) throw err;
      await new Promise((resolve) => setTimeout(resolve, attempt === 1 ? 300 : 900));
    }
  }
  throw last ?? new ApiError(-2, NETWORK_MESSAGE);
}

export function apiGet<T>(
  path: string,
  params?: Record<string, QueryValue>,
  call?: ApiCallOptions,
): Promise<T> {
  return request<T>('GET', path, { params, call, read: true });
}

export function apiPost<T>(path: string, body: unknown, call?: ApiCallOptions): Promise<T> {
  return request<T>('POST', path, { body, call, read: false });
}

export function apiPatch<T>(path: string, body: unknown, call?: ApiCallOptions): Promise<T> {
  return request<T>('PATCH', path, { body, call, read: false });
}

/** 422 / 10007 / 10008：属于「数据不足」或「依赖服务降级」，不是普通报错。 */
export function isInsufficientError(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false;
  if (error.code === 10007 || error.code === 10008 || error.code === 422) return true;
  return error.http_status === 422 && Array.isArray(error.detail?.['missing']);
}

export function missingOf(error: unknown): string[] {
  if (!(error instanceof ApiError)) return [];
  const raw = error.detail?.['missing'];
  return Array.isArray(raw) ? raw.filter((item): item is string => typeof item === 'string') : [];
}

export function asApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  return new ApiError(-1, error instanceof Error ? error.message : '未知错误');
}

export function toPage<T>(data: unknown): Page<T> {
  if (Array.isArray(data)) {
    return { items: data as T[], total: data.length, page: 1, page_size: data.length };
  }
  const obj = (typeof data === 'object' && data !== null ? data : {}) as Record<string, unknown>;
  const items = Array.isArray(obj.items) ? (obj.items as T[]) : [];
  return {
    items,
    total: typeof obj.total === 'number' ? obj.total : items.length,
    page: typeof obj.page === 'number' ? obj.page : 1,
    page_size: typeof obj.page_size === 'number' ? obj.page_size : items.length,
  };
}
