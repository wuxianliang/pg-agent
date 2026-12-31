/**
 * Loopback mock of the V29 G8-A control plane used by the A2 e2e.
 *
 * It implements the *wire* DTOs the BFF is written against, not the Python
 * internals:
 *   POST /start                                  -> `{ok, disposition, session_id, run_id, generation, status, wake}`
 *   GET  /snapshot?session_id=&run_id=&generation= -> `{ok, ..., status, terminal, effects, result}`
 *   GET  /stream?cursor=...                      -> A1-read `v29-stream-http/v1` page + wait
 *
 * The control surface and the stream surface listen on **separate ports**, as
 * A1-start and A1-read may be separate loopback processes: the BFF must be able
 * to point `V29_CONTROL_URL` and `V29_STREAM_URL` at different bases.
 *
 * Everything is counted so a test can assert from the control plane's side:
 * zero starts on reconnect, zero cancels (there is no cancel route at all), the
 * exact cursor each stream read used, and which reads were refused.
 */

import http from "node:http";
import type { AddressInfo } from "node:net";

const TEXT_KIND = "model_text_chunk/v1";

export type Entry = {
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

export type RequestRecord = { method: string; path: string; status: number; cursor: string | null };

export class MockA1 {
  readonly token = "test-control-token";
  readonly principal = "local-owner";

  private controlServer: http.Server | null = null;
  private streamServer: http.Server | null = null;
  private controlAddress: string | null = null;
  private streamAddress: string | null = null;

  // session/run state
  readonly sessionId = "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa";
  readonly runId = "bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb";
  private binding: { clientSessionKey: string; requestKey: string; generation: number } | null = null;
  private status = "running";
  private cleanup: "none" | "pending" = "none";
  private blockedUnknown = false;
  private debt: Record<string, number> = {};
  private result: Record<string, unknown> | null = null;
  private effects: Record<string, number> = {
    total: 0,
    model: 0,
    tool: 0,
    settled: 0,
    ready: 0,
    claimed: 0,
    succeeded: 0,
    failed: 0,
    unknown: 0,
    cancelled: 0,
  };

  // stream state
  private entries: Entry[] = [];
  private seq = 0;
  private sealed = false;
  private terminalSeq: number | null = null;
  private expiredAfter: number | null = null;
  private forcedStreamError: { code: string; status: number; hint?: number } | null = null;
  private waiters: Array<() => void> = [];

  readonly requests: RequestRecord[] = [];
  readonly counts = {
    startCalls: 0,
    startCommitted: 0,
    startReplay: 0,
    startConflicts: 0,
    snapshotCalls: 0,
    streamCalls: 0,
    denied: 0,
    invalidCursor: 0,
    expired: 0,
    cancels: 0,
  };
  readonly streamCursors: Array<string | null> = [];

  async start(): Promise<string> {
    this.controlServer = http.createServer((req, res) => {
      void this.handle(req, res, "control");
    });
    this.streamServer = http.createServer((req, res) => {
      void this.handle(req, res, "stream");
    });
    await Promise.all([
      new Promise<void>((resolve) => (this.controlServer as http.Server).listen(0, "127.0.0.1", resolve)),
      new Promise<void>((resolve) => (this.streamServer as http.Server).listen(0, "127.0.0.1", resolve)),
    ]);
    const controlPort = (this.controlServer.address() as AddressInfo).port;
    const streamPort = (this.streamServer.address() as AddressInfo).port;
    this.controlAddress = `http://127.0.0.1:${controlPort}`;
    this.streamAddress = `http://127.0.0.1:${streamPort}`;
    return this.controlAddress;
  }

  /** A1-start base (POST /start, GET /snapshot). */
  baseUrl(): string {
    if (this.controlAddress === null) throw new Error("mock not running");
    return this.controlAddress;
  }

  /** A1-read base (GET /stream); deliberately a different port. */
  streamBaseUrl(): string {
    if (this.streamAddress === null) throw new Error("mock not running");
    return this.streamAddress;
  }

  async stop(): Promise<void> {
    const servers = [this.controlServer, this.streamServer];
    this.controlServer = null;
    this.streamServer = null;
    this.controlAddress = null;
    this.streamAddress = null;
    this.wake();
    for (const server of servers) {
      if (server === null) continue;
      const closed = new Promise<void>((resolve) => server.close(() => resolve()));
      server.closeAllConnections();
      await closed;
    }
  }

  /**
   * Pretend a run already exists (committed history without a start call), the
   * situation a reconnecting browser actually faces.
   */
  seedBinding(requestKey = "seeded-request"): void {
    this.binding = { clientSessionKey: "seeded-client", requestKey, generation: 1 };
  }

  // -- controls ---------------------------------------------------------

  commitText(messageId: string, text: string): Entry {
    const deltaIndex = this.entries.filter((entry) => entry.message_id === messageId).length + 1;
    const entry: Entry = {
      global_seq: ++this.seq,
      kind: TEXT_KIND,
      message_id: messageId,
      delta_index: deltaIndex,
      effect_id: `effect-${messageId}`,
      attempt: 1,
      fence: 1,
      text,
      payload_sha256: `sha256-${this.seq}`,
      byte_length: Buffer.byteLength(text, "utf8"),
    };
    this.entries.push(entry);
    this.effects.total += 1;
    this.effects.model += 1;
    this.effects.settled += 1;
    this.effects.succeeded += 1;
    this.wake();
    return entry;
  }

  /** Commit a non-text entry: the projection must surface identifiers only. */
  commitForeign(kind: string): Entry {
    const entry: Entry = {
      global_seq: ++this.seq,
      kind,
      message_id: null,
      delta_index: null,
      effect_id: "effect-tool-1",
      attempt: 1,
      fence: 1,
      text: null,
      payload_sha256: `sha256-${this.seq}`,
      byte_length: 0,
    };
    this.entries.push(entry);
    this.wake();
    return entry;
  }

  seal(input: { status?: string; cleanup?: "none" | "pending" } = {}): void {
    this.sealed = true;
    this.terminalSeq = this.seq;
    this.status = input.status ?? "terminal_success";
    this.cleanup = input.cleanup ?? "none";
    this.result = { reason: this.status };
    this.wake();
  }

  pauseWith(reason: "blocked_unknown" | "debt_pending"): void {
    if (reason === "blocked_unknown") this.blockedUnknown = true;
    else this.debt = { delivery: 1 };
    this.wake();
  }

  /** Refuse the next stream read (once) with an A1-read error code. */
  failNextStream(code: string, status: number, hint?: number): void {
    this.forcedStreamError = { code, status, hint };
  }

  /** Simulate a cursor that the reader no longer accepts. */
  expireCursorsAfter(seq: number): void {
    this.expiredAfter = seq;
  }

  get lastGlobalSeq(): number {
    return this.seq;
  }

  // -- HTTP -------------------------------------------------------------

  private wake(): void {
    const waiters = this.waiters;
    this.waiters = [];
    for (const resolve of waiters) resolve();
  }

  private async waitForChange(ms: number): Promise<void> {
    await new Promise<void>((resolve) => {
      const timer = setTimeout(() => {
        this.waiters = this.waiters.filter((item) => item !== wrapped);
        resolve();
      }, ms);
      const wrapped = (): void => {
        clearTimeout(timer);
        resolve();
      };
      this.waiters.push(wrapped);
    });
  }

  private async handle(req: http.IncomingMessage, res: http.ServerResponse, surface: "control" | "stream"): Promise<void> {
    const url = new URL(req.url ?? "/", "http://127.0.0.1");
    const path = url.pathname;
    const chunks: Buffer[] = [];
    for await (const chunk of req) chunks.push(chunk as Buffer);
    const raw = Buffer.concat(chunks).toString("utf8");
    const record: RequestRecord = { method: req.method ?? "GET", path, status: 0, cursor: url.searchParams.get("cursor") };
    const reply = (status: number, body: unknown): void => {
      record.status = status;
      this.requests.push(record);
      if (res.destroyed || res.writableEnded) return;
      const payload = JSON.stringify(body);
      res.writeHead(status, { "content-type": "application/json", "content-length": Buffer.byteLength(payload) });
      res.end(payload);
    };
    const auth = req.headers.authorization;
    if (typeof auth !== "string" || auth !== `Bearer ${this.token}`) {
      this.counts.denied += 1;
      reply(401, { v: 1, schema: "v29-stream-http/v1", ok: false, error: { code: "unauthenticated", status: 401, retryable: false } });
      return;
    }

    if (surface === "control" && path === "/start" && req.method === "POST") return this.handleStart(raw, reply);
    if (surface === "control" && path === "/snapshot" && req.method === "GET") return this.handleSnapshot(url, reply);
    if (surface === "stream" && path === "/stream" && req.method === "GET") return this.handleStream(url, reply);
    if (path.includes("cancel")) {
      this.counts.cancels += 1;
      reply(404, { ok: false, error: { code: "not_found", status: 404 } });
      return;
    }
    reply(404, { ok: false, error: { code: "not_found", status: 404 } });
  }

  private parse(raw: string): Record<string, unknown> | null {
    try {
      const parsed = JSON.parse(raw) as unknown;
      return typeof parsed === "object" && parsed !== null ? (parsed as Record<string, unknown>) : null;
    } catch {
      return null;
    }
  }

  private handleStart(raw: string, reply: (status: number, body: unknown) => void): void {
    this.counts.startCalls += 1;
    const body = this.parse(raw);
    const keys = ["v", "principal", "client_session_key", "request_key", "text"];
    if (body === null || Object.keys(body).length !== keys.length || keys.some((key) => !(key in body))) {
      reply(200, { v: 1, ok: false, disposition: "invalid", error: { code: "invalid_args", retryable: false } });
      return;
    }
    if (body.v !== 1 || body.principal !== this.principal) {
      reply(200, { v: 1, ok: false, disposition: "invalid", error: { code: "not_found_or_denied", retryable: false } });
      return;
    }
    const clientSessionKey = body.client_session_key;
    const requestKey = body.request_key;
    if (typeof clientSessionKey !== "string" || typeof requestKey !== "string" || typeof body.text !== "string") {
      reply(200, { v: 1, ok: false, disposition: "invalid", error: { code: "invalid_args", retryable: false } });
      return;
    }
    if (this.binding !== null) {
      if (this.binding.clientSessionKey !== clientSessionKey) {
        reply(200, { v: 1, ok: false, disposition: "invalid", error: { code: "not_found_or_denied", retryable: false } });
        return;
      }
      if (this.binding.requestKey === requestKey) {
        this.counts.startReplay += 1;
        reply(200, {
          v: 1,
          ok: true,
          disposition: "replay",
          session_id: this.sessionId,
          run_id: this.runId,
          generation: this.binding.generation,
          status: this.status,
          wake: "none",
        });
        return;
      }
      this.counts.startConflicts += 1;
      reply(200, { v: 1, ok: false, disposition: "conflict", error: { code: "session_exists", retryable: false } });
      return;
    }
    this.binding = { clientSessionKey, requestKey, generation: 1 };
    this.counts.startCommitted += 1;
    reply(200, {
      v: 1,
      ok: true,
      disposition: "committed",
      session_id: this.sessionId,
      run_id: this.runId,
      generation: 1,
      status: this.status,
      wake: "enqueued",
    });
  }

  private handleSnapshot(url: URL, reply: (status: number, body: unknown) => void): void {
    this.counts.snapshotCalls += 1;
    // GET: identity comes from the bearer token; the query names the run only.
    const sessionId = url.searchParams.get("session_id");
    const runId = url.searchParams.get("run_id");
    const generation = url.searchParams.get("generation");
    if (sessionId === null || runId === null || generation === null || !/^[0-9]{1,9}$/.test(generation)) {
      reply(400, { v: 1, ok: false, disposition: "invalid", error: { code: "invalid_args", retryable: false } });
      return;
    }
    if (this.binding === null || sessionId !== this.sessionId || runId !== this.runId) {
      this.counts.denied += 1;
      reply(403, { v: 1, ok: false, disposition: "invalid", error: { code: "not_found_or_denied", retryable: false } });
      return;
    }
    if (Number(generation) !== this.binding.generation) {
      reply(409, { v: 1, ok: false, disposition: "stale", error: { code: "stale_generation", retryable: true } });
      return;
    }
    reply(200, {
      v: 1,
      ok: true,
      disposition: "committed",
      session_id: this.sessionId,
      run_id: this.runId,
      generation: this.binding.generation,
      status: this.status,
      terminal: this.sealed,
      blocked_unknown: this.blockedUnknown,
      cancel_requested: false,
      remaining_steps: 8,
      steps_settled: this.effects.settled,
      effects: { ...this.effects },
      result: this.result,
    });
  }

  private async handleStream(
    url: URL,
    reply: (status: number, body: unknown) => void,
  ): Promise<void> {
    this.counts.streamCalls += 1;
    const cursorParam = url.searchParams.get("cursor");
    this.streamCursors.push(cursorParam);

    if (this.forcedStreamError !== null) {
      const forced = this.forcedStreamError;
      this.forcedStreamError = null;
      if (forced.code === "invalid_cursor") this.counts.invalidCursor += 1;
      reply(forced.status, {
        v: 1,
        schema: "v29-stream-http/v1",
        ok: false,
        ...(forced.hint === undefined ? {} : { hint_after_global_seq: forced.hint }),
        error: { code: forced.code, status: forced.status, retryable: forced.status === 409 || forced.status === 503 },
      });
      return;
    }

    let after = 0;
    if (cursorParam !== null && cursorParam !== "") {
      const decoded = this.decodeCursor(cursorParam);
      if (decoded === null) {
        this.counts.invalidCursor += 1;
        reply(400, {
          v: 1,
          schema: "v29-stream-http/v1",
          ok: false,
          error: { code: "invalid_cursor", status: 400, retryable: false },
        });
        return;
      }
      if (
        this.binding === null ||
        decoded.session_id !== this.sessionId ||
        decoded.run_id !== this.runId ||
        decoded.binding_generation !== this.binding.generation
      ) {
        this.counts.denied += 1;
        reply(403, {
          v: 1,
          schema: "v29-stream-http/v1",
          ok: false,
          error: { code: "not_found_or_denied", status: 403, retryable: false },
        });
        return;
      }
      after = decoded.after_global_seq;
      if (this.expiredAfter !== null && after < this.expiredAfter && this.entries.length > 0) {
        this.counts.expired += 1;
        const hint = this.entries[this.entries.length - 1].global_seq;
        reply(409, {
          v: 1,
          schema: "v29-stream-http/v1",
          ok: false,
          hint_after_global_seq: hint,
          error: { code: "cursor_expired", status: 409, retryable: true },
        });
        return;
      }
    }

    const timeoutMs = Math.min(Number(url.searchParams.get("timeout_ms") ?? "2000"), 25_000);
    const limit = Math.min(Number(url.searchParams.get("limit") ?? "50"), 500);
    const deadline = Date.now() + timeoutMs;
    for (;;) {
      const pending = this.entries.filter((entry) => entry.global_seq > after);
      if (pending.length > 0 || this.sealed || this.blockedUnknown || Object.keys(this.debt).length > 0) break;
      const remaining = deadline - Date.now();
      if (remaining <= 0) break;
      await this.waitForChange(remaining);
    }

    const page = this.entries.filter((entry) => entry.global_seq > after).slice(0, limit);
    const lastSeq = page.length > 0 ? page[page.length - 1].global_seq : after;
    const sealedCatchUp = this.sealed && lastSeq >= this.seq;
    const paused = this.blockedUnknown || Object.keys(this.debt).length > 0;
    const tailState = paused ? "paused" : sealedCatchUp ? "terminal" : "open";
    const body = {
      v: 1,
      schema: "v29-stream-http/v1",
      ok: true,
      read: {
        v: 1,
        schema: "v29-stream-read/v1",
        session_id: this.sessionId,
        run_id: this.runId,
        binding_generation: this.binding?.generation ?? 1,
        cursor: this.encodeCursor(lastSeq),
        from_global_seq: after + 1,
        after_global_seq: lastSeq,
        high_watermark: this.seq,
        terminal_global_seq: this.terminalSeq,
        run_status: this.status,
        tail_state: tailState,
        cleanup_status: this.cleanup,
        debt_summary: { ...this.debt },
        entries: page,
        has_more: lastSeq < this.seq,
        stop_reason: paused ? (this.blockedUnknown ? "blocked_unknown" : "debt_pending") : null,
      },
      wait: {
        schema: "v29-subscriptions/v1",
        status: paused ? "paused" : sealedCatchUp ? "terminal" : page.length > 0 ? "ready" : "timeout",
        pages: 1,
        elapsed_ms: Math.min(timeoutMs, Math.max(0, timeoutMs - Math.max(0, deadline - Date.now()))),
        poll_interval_ms: 5,
        max_pages: 400,
      },
    };
    reply(200, body);
  }

  private encodeCursor(after: number): string {
    return Buffer.from(
      JSON.stringify({
        after_global_seq: after,
        binding_generation: this.binding?.generation ?? 1,
        run_id: this.runId,
        schema: "v29-stream-cursor/v1",
        session_id: this.sessionId,
      }),
      "utf8",
    ).toString("base64url");
  }

  private decodeCursor(
    value: string,
  ): { after_global_seq: number; binding_generation: number; session_id: string; run_id: string } | null {
    try {
      const parsed = JSON.parse(Buffer.from(value, "base64url").toString("utf8")) as Record<string, unknown>;
      if (parsed.schema !== "v29-stream-cursor/v1") return null;
      if (typeof parsed.after_global_seq !== "number" || typeof parsed.binding_generation !== "number") return null;
      if (typeof parsed.session_id !== "string" || typeof parsed.run_id !== "string") return null;
      return {
        after_global_seq: parsed.after_global_seq,
        binding_generation: parsed.binding_generation,
        session_id: parsed.session_id,
        run_id: parsed.run_id,
      };
    } catch {
      return null;
    }
  }
}
