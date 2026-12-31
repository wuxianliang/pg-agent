/**
 * Typed client for the V29 G8-A control plane (A1-start / A1-read).
 *
 * The BFF is the only caller: it holds the opaque control token and the
 * authorized principal, and it never hands either to the browser. Each method
 * maps one HTTP call to one DTO; nothing here starts, claims, cancels or
 * re-drives anything beyond the single `start` verb.
 *
 * Upstream mapping (the A1 contract; see README §4):
 *   POST {base}/start                          body = `v29-control-start/v1`
 *   GET  {base}/snapshot?session_id=&run_id=&generation=
 *   GET  {streamBase}/stream?cursor=&limit=&max_bytes=&timeout_ms=
 *
 * `snapshot` and `stream` are GET reads: they never start, claim or drive. The
 * principal comes from the bearer token server-side, so it is not repeated in
 * the query. `streamBase` defaults to `base` because A1-read may be served by a
 * separate loopback process (its own `port=0`).
 */

export const CONTROL_VERSION = 1;
export const STREAM_HTTP_SCHEMA = "v29-stream-http/v1";
export const STREAM_READ_SCHEMA = "v29-stream-read/v1";
export const TEXT_ENTRY_KIND = "model_text_chunk/v1";

export type ControlErrorCode =
  | "invalid_args"
  | "request_conflict"
  | "session_exists"
  | "not_found_or_denied"
  | "stale_generation"
  | "config_unknown"
  | "policy_mismatch"
  | "invalid_state"
  | "provider_unavailable"
  | "unknown"
  | "invalid_cursor"
  | "unauthenticated"
  | "binding_mismatch"
  | "cursor_expired"
  | "reader_unavailable"
  | "subscription_limit"
  | "reader_contract"
  | "internal"
  | "invalid_request"
  | "upstream_unreachable"
  | "upstream_bad_response";

export class ControlError extends Error {
  readonly code: ControlErrorCode;
  readonly status: number;
  readonly retryable: boolean;
  readonly hintAfterGlobalSeq: number | null;

  constructor(input: {
    code: ControlErrorCode;
    status?: number;
    retryable?: boolean;
    hintAfterGlobalSeq?: number | null;
    message?: string;
  }) {
    super(input.message ?? input.code);
    this.name = "ControlError";
    this.code = input.code;
    this.status = input.status ?? 0;
    this.retryable = input.retryable ?? false;
    this.hintAfterGlobalSeq = input.hintAfterGlobalSeq ?? null;
  }
}

export type StartResponse = {
  v: number;
  ok: true;
  disposition: "committed" | "replay";
  session_id: string;
  run_id: string;
  generation: number;
  status: string;
  wake: "enqueued" | "deduplicated" | "none";
};

export type SnapshotResponse = {
  v: number;
  ok: true;
  disposition: "committed";
  session_id: string;
  run_id: string;
  generation: number;
  status: string;
  terminal: boolean;
  blocked_unknown: boolean;
  cancel_requested: boolean;
  remaining_steps: number;
  steps_settled: number;
  effects: Record<string, number>;
  result: Record<string, unknown> | null;
};

export type StreamEntry = {
  global_seq: number;
  kind: string;
  message_id: string | null;
  delta_index: number | null;
  effect_id: string | null;
  attempt: number | null;
  fence: number | null;
  text: string | null;
  payload_sha256: string;
  byte_length: number;
};

export type StreamRead = {
  v: number;
  schema: string;
  session_id: string;
  run_id: string;
  binding_generation: number;
  cursor: string;
  from_global_seq: number;
  after_global_seq: number;
  high_watermark: number;
  terminal_global_seq: number | null;
  run_status: string;
  tail_state: "open" | "terminal" | "paused";
  cleanup_status: "none" | "pending";
  debt_summary: Record<string, number>;
  entries: StreamEntry[];
  has_more: boolean;
  stop_reason: string | null;
};

export type StreamWait = {
  schema: string;
  status: "ready" | "terminal" | "paused" | "timeout" | "disconnected" | "released";
  pages: number;
  elapsed_ms: number;
  poll_interval_ms: number;
  max_pages: number;
};

export type StreamResponse = {
  v: number;
  schema: string;
  ok: true;
  read: StreamRead | null;
  wait: StreamWait;
};

export type ControlConfig = {
  /** A1-start control server base (POST /start, GET /snapshot). */
  baseUrl: string;
  /** A1-read stream server base; defaults to `baseUrl` when it is the same server. */
  streamUrl?: string;
  token: string;
  principal: string;
  /** Per-call upstream timeout; stream calls get their own budget. */
  timeoutMs?: number;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function errorFromPayload(payload: unknown): ControlError | null {
  if (!isRecord(payload)) return null;
  const error = payload.error;
  if (!isRecord(error)) return null;
  const code = typeof error.code === "string" ? error.code : "unknown";
  const status = typeof error.status === "number" ? error.status : 0;
  const retryable = error.retryable === true;
  const hint = typeof payload.hint_after_global_seq === "number" ? payload.hint_after_global_seq : null;
  return new ControlError({ code: code as ControlErrorCode, status, retryable, hintAfterGlobalSeq: hint });
}

export class ControlClient {
  readonly config: ControlConfig;

  constructor(config: ControlConfig) {
    this.config = { ...config, baseUrl: config.baseUrl.replace(/\/$/, "") };
  }

  private get base(): string {
    return this.config.baseUrl;
  }

  private get streamBase(): string {
    return (this.config.streamUrl ?? this.config.baseUrl).replace(/\/$/, "");
  }

  private headers(json: boolean): Record<string, string> {
    return {
      authorization: `Bearer ${this.config.token}`,
      accept: "application/json",
      ...(json ? { "content-type": "application/json" } : {}),
    };
  }

  private async postJson(pathname: string, body: unknown, timeoutMs: number): Promise<unknown> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(`${this.base}${pathname}`, {
        method: "POST",
        headers: this.headers(true),
        body: JSON.stringify(body),
        signal: controller.signal,
      });
      const text = await response.text();
      let payload: unknown = null;
      try {
        payload = text === "" ? null : JSON.parse(text);
      } catch {
        throw new ControlError({ code: "upstream_bad_response", status: response.status });
      }
      const error = errorFromPayload(payload);
      if (error !== null) throw error;
      if (!response.ok) {
        throw new ControlError({
          code: response.status === 401 ? "unauthenticated" : "upstream_bad_response",
          status: response.status,
        });
      }
      return payload;
    } catch (error) {
      if (error instanceof ControlError) throw error;
      if (controller.signal.aborted) {
        throw new ControlError({ code: "upstream_unreachable", retryable: true, message: "control timeout" });
      }
      throw new ControlError({
        code: "upstream_unreachable",
        retryable: true,
        message: error instanceof Error ? error.message : "control unreachable",
      });
    } finally {
      clearTimeout(timer);
    }
  }

  private async getJson(pathname: string, timeoutMs: number): Promise<unknown> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(`${this.base}${pathname}`, {
        method: "GET",
        headers: this.headers(false),
        signal: controller.signal,
      });
      const text = await response.text();
      let payload: unknown = null;
      try {
        payload = text === "" ? null : JSON.parse(text);
      } catch {
        throw new ControlError({ code: "upstream_bad_response", status: response.status });
      }
      const error = errorFromPayload(payload);
      if (error !== null) throw error;
      if (!response.ok) {
        throw new ControlError({
          code: response.status === 401 ? "unauthenticated" : "upstream_bad_response",
          status: response.status,
        });
      }
      return payload;
    } catch (error) {
      if (error instanceof ControlError) throw error;
      if (controller.signal.aborted) {
        throw new ControlError({ code: "upstream_unreachable", retryable: true, message: "control timeout" });
      }
      throw new ControlError({
        code: "upstream_unreachable",
        retryable: true,
        message: error instanceof Error ? error.message : "control unreachable",
      });
    } finally {
      clearTimeout(timer);
    }
  }

  async start(input: { clientSessionKey: string; requestKey: string; text: string }): Promise<StartResponse> {
    const payload = await this.postJson(
      "/start",
      {
        v: CONTROL_VERSION,
        principal: this.config.principal,
        client_session_key: input.clientSessionKey,
        request_key: input.requestKey,
        text: input.text,
      },
      this.config.timeoutMs ?? 10_000,
    );
    if (!isRecord(payload) || payload.ok !== true) {
      throw new ControlError({ code: "upstream_bad_response" });
    }
    const disposition = payload.disposition;
    if (disposition !== "committed" && disposition !== "replay") {
      throw new ControlError({ code: "upstream_bad_response" });
    }
    for (const key of ["session_id", "run_id"] as const) {
      if (typeof payload[key] !== "string") throw new ControlError({ code: "upstream_bad_response" });
    }
    if (typeof payload.generation !== "number" || typeof payload.status !== "string") {
      throw new ControlError({ code: "upstream_bad_response" });
    }
    return payload as unknown as StartResponse;
  }

  async snapshot(input: { sessionId: string; runId: string; generation: number }): Promise<SnapshotResponse> {
    const search = new URLSearchParams({
      session_id: input.sessionId,
      run_id: input.runId,
      generation: String(input.generation),
    });
    const payload = await this.getJson(`/snapshot?${search.toString()}`, this.config.timeoutMs ?? 10_000);
    if (!isRecord(payload) || payload.ok !== true) {
      throw new ControlError({ code: "upstream_bad_response" });
    }
    return payload as unknown as SnapshotResponse;
  }

  async stream(input: {
    cursor: string | null;
    limit?: number;
    maxBytes?: number;
    timeoutMs?: number;
    signal?: AbortSignal;
  }): Promise<StreamResponse> {
    const search = new URLSearchParams();
    if (input.cursor !== null) search.set("cursor", input.cursor);
    if (input.limit !== undefined) search.set("limit", String(input.limit));
    if (input.maxBytes !== undefined) search.set("max_bytes", String(input.maxBytes));
    if (input.timeoutMs !== undefined) search.set("timeout_ms", String(input.timeoutMs));
    const budget = (input.timeoutMs ?? 25_000) + 10_000;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), budget);
    const onAbort = (): void => controller.abort();
    input.signal?.addEventListener("abort", onAbort);
    try {
      const response = await fetch(`${this.streamBase}/stream?${search.toString()}`, {
        headers: this.headers(false),
        signal: controller.signal,
      });
      const text = await response.text();
      let payload: unknown = null;
      try {
        payload = text === "" ? null : JSON.parse(text);
      } catch {
        throw new ControlError({ code: "upstream_bad_response", status: response.status });
      }
      const error = errorFromPayload(payload);
      if (error !== null) throw error;
      if (!response.ok) {
        throw new ControlError({
          code: response.status === 401 ? "unauthenticated" : "upstream_bad_response",
          status: response.status,
        });
      }
      if (!isRecord(payload) || payload.ok !== true) throw new ControlError({ code: "upstream_bad_response" });
      return payload as unknown as StreamResponse;
    } catch (error) {
      if (error instanceof ControlError) throw error;
      if (input.signal?.aborted) throw new ControlError({ code: "invalid_request", message: "aborted" });
      if (controller.signal.aborted) {
        throw new ControlError({ code: "upstream_unreachable", retryable: true, message: "stream timeout" });
      }
      throw new ControlError({
        code: "upstream_unreachable",
        retryable: true,
        message: error instanceof Error ? error.message : "stream unreachable",
      });
    } finally {
      clearTimeout(timer);
      input.signal?.removeEventListener("abort", onAbort);
    }
  }
}
