// Thin fetch client for the backend's /api. One error shape, Retry-After honoured, Idempotency-Key on mutations.

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;
  retryAfterS: number | null;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}, retryAfterS: number | null = null) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
    this.retryAfterS = retryAfterS;
  }
}

type Listener = (online: boolean) => void;
const listeners = new Set<Listener>();
let online = true;

function setOnline(v: boolean) {
  if (v === online) return;
  online = v;
  listeners.forEach((l) => l(v));
}

export function onConnectivity(l: Listener): () => void {
  listeners.add(l);
  return () => listeners.delete(l);
}

export function isOnline() {
  return online;
}

/** A fresh key per user action, so a double click or network retry cannot record a decision twice. */
export function newIdempotencyKey(): string {
  const bytes = new Uint8Array(12);
  crypto.getRandomValues(bytes);
  return "ui-" + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Longest wait the client absorbs silently before showing the analyst a countdown instead. */
const AUTO_RETRY_MAX_S = 4;

interface Options {
  body?: unknown;
  idempotencyKey?: string;
  signal?: AbortSignal;
}

async function once(method: string, path: string, opts: Options): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (opts.idempotencyKey) headers["Idempotency-Key"] = opts.idempotencyKey;
  try {
    const r = await fetch(`/api${path}`, {
      method,
      headers,
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      credentials: "same-origin",
      signal: opts.signal,
    });
    setOnline(true);
    return r;
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    setOnline(false);
    throw new ApiError(0, "offline", "The auditor service cannot be reached. Check that the API is running on port 8020.");
  }
}

async function toError(r: Response): Promise<ApiError> {
  const ra = r.headers.get("Retry-After");
  const retry = ra && /^\d+$/.test(ra) ? Number(ra) : null;
  let code = "http_" + r.status;
  let message = `Request failed (${r.status})`;
  let details: Record<string, unknown> = {};
  try {
    const j = await r.json();
    if (j && j.error) {
      code = j.error.code ?? code;
      message = j.error.message ?? message;
      details = j.error.details ?? {};
    }
  } catch {
    /* body was not JSON: keep the generic message */
  }
  if (r.status === 502 && code === "http_502") message = "The development proxy could not reach the API (is it running on port 8020?)";
  return new ApiError(r.status, code, message, details, retry);
}

export async function api<T>(method: string, path: string, opts: Options = {}): Promise<T> {
  // A request is retried automatically only when repeating it is safe: reads, or writes that carry an Idempotency-Key.
  const repeatable = method === "GET" || Boolean(opts.idempotencyKey);
  for (let attempt = 0; ; attempt++) {
    const r = await once(method, path, opts);
    if (r.ok) {
      if (r.status === 204) return undefined as T;
      return (await r.json()) as T;
    }
    const err = await toError(r);
    const waitable = (r.status === 429 || (r.status === 503 && err.code === "busy")) && err.retryAfterS !== null;
    if (repeatable && waitable && attempt === 0 && (err.retryAfterS ?? 99) <= AUTO_RETRY_MAX_S) {
      await sleep((err.retryAfterS ?? 1) * 1000);
      continue;
    }
    throw err;
  }
}

export const get = <T>(path: string, signal?: AbortSignal) => api<T>("GET", path, { signal });
export const post = <T>(path: string, body?: unknown, idempotencyKey?: string) => api<T>("POST", path, { body, idempotencyKey });
export const put = <T>(path: string, body?: unknown) => api<T>("PUT", path, { body });
export const del = <T>(path: string) => api<T>("DELETE", path);

export function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}
