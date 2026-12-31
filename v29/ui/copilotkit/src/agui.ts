/**
 * AG-UI projection for V29 committed stream facts.
 *
 * Rules (frozen for A2; see README §5):
 *   - one committed `model_text_chunk/v1` entry -> exactly one
 *     `TEXT_MESSAGE_CONTENT`; never merged, never split;
 *   - `TEXT_MESSAGE_START` once per `message_id`, `TEXT_MESSAGE_END` before the
 *     message changes or the stream stops;
 *   - terminal is only mapped after the marker AND after every visible entry
 *     has been emitted (`tail_state == "terminal"` already implies the read
 *     caught up with `terminal_global_seq`);
 *   - any paused/blocked/debt/cleanup-pending/terminal-failure state is an
 *     explicit non-success (`RUN_ERROR` with a stable `V29_*` code), never a
 *     quiet `RUN_FINISHED`;
 *   - non-text entries and tool state surface only whitelisted identifiers:
 *     no payload, no reasoning, no source bytes, no secrets.
 */

import type { BaseEvent } from "@ag-ui/core";

import { TEXT_ENTRY_KIND, type StreamEntry, type StreamRead } from "./control.ts";

export const RUN_THREAD_PREFIX = "v29r.";
export const START_THREAD_PREFIX = "v29n.";

export type RunThread = { sessionId: string; runId: string; generation: number };

export function threadIdForRun(input: RunThread): string {
  return `${RUN_THREAD_PREFIX}${input.sessionId}.${input.runId}.${input.generation}`;
}

export function parseRunThreadId(threadId: string): RunThread | null {
  if (!threadId.startsWith(RUN_THREAD_PREFIX)) return null;
  const [sessionId, runId, generation, ...rest] = threadId.slice(RUN_THREAD_PREFIX.length).split(".");
  if (rest.length > 0) return null;
  if (sessionId === undefined || runId === undefined || generation === undefined) return null;
  if (!/^[0-9a-fA-F-]{36}$/.test(sessionId) || !/^[0-9a-fA-F-]{36}$/.test(runId)) return null;
  if (!/^\d{1,9}$/.test(generation)) return null;
  return { sessionId, runId, generation: Number(generation) };
}

export function threadIdForStart(clientSessionKey: string): string {
  return `${START_THREAD_PREFIX}${Buffer.from(clientSessionKey, "utf8").toString("base64url")}`;
}

export function parseStartThreadId(threadId: string): string | null {
  if (!threadId.startsWith(START_THREAD_PREFIX)) return null;
  try {
    const decoded = Buffer.from(threadId.slice(START_THREAD_PREFIX.length), "base64url").toString("utf8");
    return decoded.length > 0 ? decoded : null;
  } catch {
    return null;
  }
}

export type CursorParts = {
  sessionId: string;
  runId: string;
  generation: number;
  afterGlobalSeq: number;
};

/** `v29-stream-cursor/v1`: base64url(canonical JSON), no padding. */
export function encodeCursor(parts: CursorParts): string {
  const canonical = JSON.stringify({
    after_global_seq: parts.afterGlobalSeq,
    binding_generation: parts.generation,
    run_id: parts.runId,
    schema: "v29-stream-cursor/v1",
    session_id: parts.sessionId,
  });
  return Buffer.from(canonical, "utf8").toString("base64url");
}

export function decodeCursor(value: string): CursorParts | null {
  try {
    const parsed = JSON.parse(Buffer.from(value, "base64url").toString("utf8")) as Record<string, unknown>;
    if (parsed.schema !== "v29-stream-cursor/v1") return null;
    if (typeof parsed.session_id !== "string" || typeof parsed.run_id !== "string") return null;
    if (typeof parsed.binding_generation !== "number" || typeof parsed.after_global_seq !== "number") return null;
    if (!Number.isSafeInteger(parsed.after_global_seq) || parsed.after_global_seq < 0) return null;
    if (!Number.isSafeInteger(parsed.binding_generation) || parsed.binding_generation < 0) return null;
    return {
      sessionId: parsed.session_id,
      runId: parsed.run_id,
      generation: parsed.binding_generation,
      afterGlobalSeq: parsed.after_global_seq,
    };
  } catch {
    return null;
  }
}

export type Emit = (event: BaseEvent) => void;

function custom(name: string, value: Record<string, unknown>): BaseEvent {
  return { type: "CUSTOM", name, value } as BaseEvent;
}

/**
 * Maps pages of committed entries onto one AG-UI run/thread.
 *
 * The projector is stateful only for "which message is open"; it never buffers
 * text and never decides success on its own.
 */
export class AguiProjection {
  readonly threadId: string;
  readonly runId: string;
  private readonly emit: Emit;
  private readonly identity: RunThread;
  private openMessageId: string | null = null;
  private sawEntries = 0;
  private lastCursor: string | null = null;

  constructor(input: { threadId: string; runId: string; identity: RunThread; emit: Emit }) {
    this.threadId = input.threadId;
    this.runId = input.runId;
    this.identity = input.identity;
    this.emit = input.emit;
  }

  get textEntryCount(): number {
    return this.sawEntries;
  }

  get cursor(): string | null {
    return this.lastCursor;
  }

  start(): void {
    this.emit({ type: "RUN_STARTED", threadId: this.threadId, runId: this.runId } as BaseEvent);
  }

  private closeMessage(): void {
    if (this.openMessageId === null) return;
    this.emit({ type: "TEXT_MESSAGE_END", messageId: this.openMessageId } as BaseEvent);
    this.openMessageId = null;
  }

  /** Emit every visible entry of one page, in `global_seq` order. */
  applyPage(page: StreamRead): void {
    for (const entry of page.entries) {
      this.applyEntry(entry, page);
    }
    this.lastCursor = page.cursor;
    this.emit(
      custom("v29.state", {
        v: 1,
        status: page.run_status,
        tail_state: page.tail_state,
        cleanup_status: page.cleanup_status,
        debt: page.debt_summary,
        after_global_seq: page.after_global_seq,
        high_watermark: page.high_watermark,
        terminal_global_seq: page.terminal_global_seq,
      }),
    );
  }

  private applyEntry(entry: StreamEntry, page: StreamRead): void {
    const messageId = entry.message_id ?? `seq-${entry.global_seq}`;
    if (entry.kind !== TEXT_ENTRY_KIND || entry.text === null) {
      // Not a visible text chunk: surface identifiers only, never payload.
      this.closeMessage();
      this.emit(
        custom("v29.tool_status", {
          v: 1,
          kind: entry.kind,
          message_id: entry.message_id,
          effect_id: entry.effect_id,
          attempt: entry.attempt,
          fence: entry.fence,
          after_global_seq: entry.global_seq,
        }),
      );
      return;
    }
    if (this.openMessageId !== messageId) {
      this.closeMessage();
      this.openMessageId = messageId;
      this.emit({ type: "TEXT_MESSAGE_START", messageId, role: "assistant" } as BaseEvent);
    }
    this.emit({ type: "TEXT_MESSAGE_CONTENT", messageId, delta: entry.text } as BaseEvent);
    this.sawEntries += 1;
    this.emit(
      custom("v29.cursor", {
        v: 1,
        message_id: messageId,
        delta_index: entry.delta_index,
        after_global_seq: entry.global_seq,
        cursor: encodeCursor({ ...this.identity, afterGlobalSeq: entry.global_seq }),
      }),
    );
    if (page.terminal_global_seq !== null && entry.global_seq === page.terminal_global_seq) {
      this.closeMessage();
    }
  }

  /** Decide the terminal event from the read's own tail facts. */
  finish(page: StreamRead): void {
    this.closeMessage();
    if (page.tail_state === "open") {
      throw new Error("finish() called on an open tail");
    }
    if (page.tail_state === "paused") {
      const reason = page.stop_reason ?? "paused";
      this.emit(
        {
          type: "RUN_ERROR",
          message: `run paused: ${reason}`,
          code: `V29_PAUSED_${reason.replace(/[^A-Za-z0-9]+/g, "_").toUpperCase()}`,
        } as BaseEvent,
      );
      return;
    }
    if (page.run_status === "terminal_success" && page.cleanup_status === "none") {
      this.emit({ type: "RUN_FINISHED", threadId: this.threadId, runId: this.runId } as BaseEvent);
      return;
    }
    const suffix =
      page.cleanup_status !== "none"
        ? `cleanup_${page.cleanup_status}`
        : page.run_status.replace(/^terminal_/, "");
    this.emit(
      {
        type: "RUN_ERROR",
        message: `run finished without success: ${page.run_status} (cleanup ${page.cleanup_status})`,
        code: `V29_TERMINAL_${suffix.replace(/[^A-Za-z0-9]+/g, "_").toUpperCase()}`,
      } as BaseEvent,
    );
  }
}
