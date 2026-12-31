/**
 * Read-only AG-UI bridge: one custom `AgentRunner` for V29 runs.
 *
 * `connect` attaches to an existing run by re-authorizing the thread through the
 * control snapshot, reading committed stream facts, and continuing to subscribe.
 * It never starts, claims or cancels anything.
 *
 * `run` is the only verb that may start, and only on a not-yet-bound thread: a
 * bound thread refuses a second start instead of opening a new run.
 */

import { createHash } from "node:crypto";
import type { BaseEvent } from "@ag-ui/core";
import { AgentRunner } from "@copilotkit/runtime/v2";
import { Observable } from "rxjs";

import {
  AguiProjection,
  decodeCursor,
  parseRunThreadId,
  parseStartThreadId,
  threadIdForRun,
  type RunThread,
} from "./agui.ts";
import { ControlError, type ControlClient, type SnapshotResponse, type StreamRead } from "./control.ts";

const DEFAULT_WAIT_MS = 8_000;
const MAX_PAGES_PER_ATTACH = 10_000;

export type AttachTrace = {
  mode: "connect" | "run";
  thread_id: string;
  cursor_present: boolean;
  cursor_valid: boolean;
  cursor_after_global_seq: number | null;
  pages: number;
  entries: number;
  terminal: string;
  aborted: boolean;
  error_code: string | null;
};

type RunAgentInputLike = {
  messages?: Array<{ id?: string; role?: string; content?: unknown }>;
  forwardedProps?: Record<string, unknown>;
};

function textOf(content: unknown): string | null {
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    const parts = content.filter(
      (part): part is { type: string; text: string } =>
        typeof part === "object" && part !== null && (part as { type?: unknown }).type === "text",
    );
    if (parts.length === 0) return null;
    return parts.map((part) => part.text).join("");
  }
  return null;
}

function stableRequestKey(threadId: string, input: RunAgentInputLike): string {
  const forwarded = input.forwardedProps ?? {};
  const explicit = forwarded.__v29RequestKey;
  if (typeof explicit === "string" && explicit.length > 0) return explicit;
  const messages = input.messages ?? [];
  const lastUser = [...messages].reverse().find((message) => message.role === "user");
  const seed = `${threadId}\n${lastUser?.id ?? ""}\n${textOf(lastUser?.content) ?? ""}`;
  return `v29ui-${createHash("sha256").update(seed, "utf8").digest("hex").slice(0, 32)}`;
}

function custom(name: string, value: Record<string, unknown>): BaseEvent {
  return { type: "CUSTOM", name, value } as BaseEvent;
}

function runError(code: string, message: string, hint?: number | null): BaseEvent {
  const event: Record<string, unknown> = { type: "RUN_ERROR", message, code };
  if (hint !== undefined && hint !== null) event.hint_after_global_seq = hint;
  return event as BaseEvent;
}

export class V29AgentRunner extends AgentRunner {
  readonly control: ControlClient;
  readonly traces: AttachTrace[] = [];
  startCalls = 0;
  connectCalls = 0;
  stopCalls = 0;
  isRunningCalls = 0;
  /** Snapshot payloads observed, for tests that assert authorization ordering. */
  readonly snapshots: Array<Pick<SnapshotResponse, "session_id" | "run_id" | "generation" | "status">> = [];

  constructor(control: ControlClient) {
    super();
    this.control = control;
  }

  private async snapshotFor(thread: RunThread): Promise<SnapshotResponse> {
    const snapshot = await this.control.snapshot({
      sessionId: thread.sessionId,
      runId: thread.runId,
      generation: thread.generation,
    });
    this.snapshots.push({
      session_id: snapshot.session_id,
      run_id: snapshot.run_id,
      generation: snapshot.generation,
      status: snapshot.status,
    });
    return snapshot;
  }

  private pump(input: {
    threadId: string;
    thread: RunThread;
    runId: string;
    cursor: string | null;
    mode: "connect" | "run";
    binding: Record<string, unknown>;
  }): Observable<BaseEvent> {
    const trace: AttachTrace = {
      mode: input.mode,
      thread_id: input.threadId,
      cursor_present: input.cursor !== null,
      cursor_valid: false,
      cursor_after_global_seq: null,
      pages: 0,
      entries: 0,
      terminal: "none",
      aborted: false,
      error_code: null,
    };
    this.traces.push(trace);
    if (input.mode === "connect") this.connectCalls += 1;

    return new Observable<BaseEvent>((subscriber) => {
      const controller = new AbortController();
      let closed = false;
      let finished = false;
      const emit = (event: BaseEvent): void => {
        if (!closed) subscriber.next(event);
      };
      const fail = (code: string, message: string, hint?: number | null): void => {
        trace.error_code = code;
        trace.terminal = "error";
        if (!closed) {
          emit(runError(code, message, hint));
          closed = true;
          subscriber.complete();
        }
      };
      const done = (): void => {
        trace.terminal = "finished";
        finished = true;
        if (!closed) {
          closed = true;
          subscriber.complete();
        }
      };

      void (async () => {
        // 1. Re-authorize through the control plane before any stream read.
        try {
          await this.snapshotFor(input.thread);
        } catch (error) {
          if (error instanceof ControlError) {
            fail(`V29_${error.code.toUpperCase()}`, `control refused the attach: ${error.code}`, error.hintAfterGlobalSeq);
            return;
          }
          fail("V29_UNKNOWN", "control refused the attach");
          return;
        }

        // 2. Validate the saved cursor against the authorized run identity.
        //    A cursor is a position, never a grant.
        if (input.cursor !== null) {
          const decoded = decodeCursor(input.cursor);
          const valid =
            decoded !== null &&
            decoded.sessionId === input.thread.sessionId &&
            decoded.runId === input.thread.runId &&
            decoded.generation === input.thread.generation;
          trace.cursor_valid = valid;
          trace.cursor_after_global_seq = decoded?.afterGlobalSeq ?? null;
          if (!valid) {
            fail("V29_CURSOR_INVALID", "stored cursor does not belong to this run");
            return;
          }
        }

        // 3. Present the saved cursor to the reader before rebuilding. This is
        //    the only way an expired/dropped cursor is observed (the rebuild
        //    itself always starts at the authorized start), and it keeps the
        //    cursor a real read position rather than a decorative field.
        if (input.cursor !== null) {
          try {
            await this.control.stream({ cursor: input.cursor, limit: 1, timeoutMs: 1, signal: controller.signal });
          } catch (error) {
            if (controller.signal.aborted) {
              trace.aborted = true;
              return;
            }
            if (error instanceof ControlError) {
              emit(custom("v29.resync", { v: 1, code: error.code, hint_after_global_seq: error.hintAfterGlobalSeq }));
              fail(`V29_${error.code.toUpperCase()}`, `cursor refused: ${error.code}`, error.hintAfterGlobalSeq);
              return;
            }
            fail("V29_UNKNOWN", "cursor refused");
            return;
          }
        }

        const projection = new AguiProjection({
          threadId: input.threadId,
          runId: input.runId,
          identity: input.thread,
          emit,
        });
        emit(
          custom("v29.run", {
            v: 1,
            session_id: input.thread.sessionId,
            run_id: input.thread.runId,
            generation: input.thread.generation,
            thread_id: threadIdForRun(input.thread),
            cursor: input.cursor,
            ...input.binding,
          }),
        );

        // 4. Read committed history and keep subscribing. The read always
        //    starts from the authorized start: the OSS client resets message
        //    state on every connect, so a suffix-only replay would lose text
        //    (measured in W0).
        let cursor: string | null = null;
        for (let page = 0; page < MAX_PAGES_PER_ATTACH; page += 1) {
          let response;
          try {
            response = await this.control.stream({
              cursor,
              timeoutMs: DEFAULT_WAIT_MS,
              signal: controller.signal,
            });
          } catch (error) {
            if (controller.signal.aborted) {
              trace.aborted = true;
              return;
            }
            if (error instanceof ControlError) {
              const hint = error.hintAfterGlobalSeq;
              emit(
                custom("v29.resync", {
                  v: 1,
                  code: error.code,
                  hint_after_global_seq: hint,
                }),
              );
              fail(`V29_${error.code.toUpperCase()}`, `stream refused: ${error.code}`, hint);
              return;
            }
            fail("V29_UNKNOWN", "stream refused");
            return;
          }
          const read: StreamRead | null = response.read;
          if (read !== null) {
            trace.pages += 1;
            projection.applyPage(read);
            trace.entries = projection.textEntryCount;
            if (read.tail_state !== "open") {
              projection.finish(read);
              done();
              return;
            }
            cursor = read.cursor;
          }
          if (response.wait.status === "terminal" || response.wait.status === "paused") {
            if (read !== null) {
              projection.finish(read);
              done();
            } else {
              fail("V29_TAIL_STATE", "tail became terminal/paused without a readable page");
            }
            return;
          }
          if (response.wait.status === "disconnected" || response.wait.status === "released") {
            trace.aborted = true;
            return;
          }
          if (controller.signal.aborted) {
            trace.aborted = true;
            return;
          }
        }
        fail("V29_PAGE_LIMIT", "attach exceeded its page budget");

        void finished;
      })();

      return () => {
        if (!finished) trace.aborted = true;
        closed = true;
        controller.abort();
      };
    });
  }

  connect(request: { threadId: string; lastSeenEventId?: string | null; agentId?: string }): Observable<BaseEvent> {
    const thread = parseRunThreadId(request.threadId);
    if (thread === null) {
      return new Observable<BaseEvent>((subscriber) => {
        subscriber.next(
          runError(
            "V29_THREAD_UNBOUND",
            "this thread has no committed run yet; connect attaches to an existing run only",
          ),
        );
        subscriber.complete();
      });
    }
    return new Observable<BaseEvent>((subscriber) => {
      // RUN_STARTED is the protocol's first event; the read-only guarantees are
      // enforced by `pump`, which never reaches a start verb.
      subscriber.next({ type: "RUN_STARTED", threadId: request.threadId, runId: thread.runId } as BaseEvent);
      const subscription = this.pump({
        threadId: request.threadId,
        thread,
        runId: thread.runId,
        cursor: request.lastSeenEventId ?? null,
        mode: "connect",
        binding: {},
      }).subscribe({
        next: (event) => subscriber.next(event),
        error: (error) => subscriber.error(error),
        complete: () => subscriber.complete(),
      });
      return () => subscription.unsubscribe();
    });
  }

  run(request: { threadId: string; input?: RunAgentInputLike }): Observable<BaseEvent> {
    const threadId = request.threadId;
    const bound = parseRunThreadId(threadId);
    if (bound !== null) {
      return new Observable<BaseEvent>((subscriber) => {
        subscriber.next(
          runError("V29_THREAD_BOUND", "this thread is already bound to a run; a second start is refused"),
        );
        subscriber.complete();
      });
    }
    const clientSessionKey = parseStartThreadId(threadId);
    if (clientSessionKey === null) {
      return new Observable<BaseEvent>((subscriber) => {
        subscriber.next(runError("V29_THREAD_INVALID", "unrecognised thread id"));
        subscriber.complete();
      });
    }
    const input = request.input ?? {};
    const requestKey = stableRequestKey(threadId, input);
    const userText = [...(input.messages ?? [])].reverse().find((message) => message.role === "user");
    const text = textOf(userText?.content) ?? "";
    if (text.length === 0) {
      return new Observable<BaseEvent>((subscriber) => {
        subscriber.next(runError("V29_EMPTY_INPUT", "start requires one non-empty user message"));
        subscriber.complete();
      });
    }

    return new Observable<BaseEvent>((subscriber) => {
      const controller = new AbortController();
      let closed = false;
      const emit = (event: BaseEvent): void => {
        if (!closed) subscriber.next(event);
      };
      const finishWith = (event: BaseEvent): void => {
        if (closed) return;
        emit(event);
        closed = true;
        subscriber.complete();
      };
      void (async () => {
        this.startCalls += 1;
        let started;
        try {
          started = await this.control.start({ clientSessionKey, requestKey, text });
        } catch (error) {
          if (error instanceof ControlError) {
            finishWith(runError(`V29_${error.code.toUpperCase()}`, `start refused: ${error.code}`, error.hintAfterGlobalSeq));
            return;
          }
          finishWith(runError("V29_UNKNOWN", "start refused"));
          return;
        }
        emit({
          type: "RUN_STARTED",
          threadId,
          runId: (input as { runId?: string }).runId ?? started.run_id,
        } as BaseEvent);
        const attach = this.pump({
          threadId,
          thread: {
            sessionId: started.session_id,
            runId: started.run_id,
            generation: started.generation,
          },
          runId: started.run_id,
          cursor: null,
          mode: "run",
          binding: {
            status: started.status,
            disposition: started.disposition,
            wake: started.wake,
          },
        });
        const subscription = attach.subscribe({
          next: (event) => emit(event),
          error: (error) => {
            if (!closed) {
              closed = true;
              subscriber.error(error);
            }
          },
          complete: () => {
            if (!closed) {
              closed = true;
              subscriber.complete();
            }
          },
        });
        if (controller.signal.aborted) subscription.unsubscribe();
      })();

      return () => {
        closed = true;
        controller.abort();
      };
    });
  }

  async isRunning(request: { threadId: string }): Promise<boolean> {
    this.isRunningCalls += 1;
    const thread = parseRunThreadId(request.threadId);
    if (thread === null) return false;
    try {
      const snapshot = await this.snapshotFor(thread);
      return snapshot.terminal !== true;
    } catch {
      return false;
    }
  }

  async stop(): Promise<boolean> {
    this.stopCalls += 1;
    // A2 v1 exposes no stop/cancel. The UI never offers it; a stray call is a
    // visible no-op rather than a silent cancel.
    return false;
  }
}
