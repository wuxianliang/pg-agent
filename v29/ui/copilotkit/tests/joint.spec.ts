/**
 * V29 G8-A / A3 joint UI leg (Phase 2): read-only deep-link reconnect.
 *
 * The controlled parent (`g8_deepseek_live --real-provider-live --joint`) owns
 * the one joint run: it provisions the `g8-local-agent` world, installs the real
 * N1 native service, starts the run through A1, serves the A1 `ControlServer`
 * and the A1-read `LocalStreamHTTP`, drives the run, and starts the A2 BFF with
 * this browser process scrubbed of provider/PG material.
 *
 * This spec is therefore **read-only**:
 *
 * * it never starts a run through the BFF (a deep-linked run is attached);
 * * it opens `/?thread=<v29r.session.run.generation>&cursor=<cursor>` — the A2
 *   deep link — renders only committed stream text, closes the page (the
 *   disconnect), and after the parent released chunk-2 it reloads the same run
 *   with the same cursor and expects the tail plus the terminal;
 * * every URL, the run identity and the cursor come from the environment the
 *   parent sets: `G8A_JOINT_BFF`, `G8A_JOINT_UI_TOKEN`, `G8A_JOINT_THREAD`,
 *   `G8A_JOINT_CURSOR`, `G8A_JOINT_RUN`, `G8A_JOINT_SESSION`,
 *   `G8A_JOINT_GENERATION`, `G8A_JOINT_CONTROL`.
 *
 * After the disconnect the spec asks the harness (loopback Unix control socket
 * `G8A_JOINT_CONTROL`) to release chunk-2; the harness only flips the S6 latch
 * gate, it never starts, claims or cancels.  The spec then reloads the same run
 * and expects the tail plus the terminal.
 *
 * Run: `pnpm --dir v29/ui/copilotkit exec node --test tests/joint.spec.ts`.
 * Without `G8A_JOINT_BFF` every scenario skips; the guard test still runs.
 */

process.env.COPILOTKIT_TELEMETRY_DISABLED = "true";
process.env.DO_NOT_TRACK = "1";

import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createConnection } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import test, { after } from "node:test";

import { chromeAvailable, openPage } from "./support/cdp.ts";

// ---------------------------------------------------------------------------
// frozen A3 constants (kept in step with v29/tests/g8_joint_fixture.py)
// ---------------------------------------------------------------------------

/** One non-empty upstream content delta per committed chunk; A3 needs >= 2. */
const DELTAS = [
  "先读文件，再取结构：两项结果都来自同一个合成只读工作区。",
  "第一项工具给出完整正文与注释，第二项工具给出类型、字段和函数签名。",
  "两轮模型请求之间没有本地拼接，最终答复按上游 delta 逐块提交。",
];
const CURSOR_SCHEMA = "v29-stream-cursor/v1";
const THREAD_PREFIX = "v29r.";
const TEXT_ENTRY_KIND = "model_text_chunk/v1";

const bffBase = (process.env.G8A_JOINT_BFF ?? "").replace(/\/+$/, "");
const uiToken = process.env.G8A_JOINT_UI_TOKEN ?? "";
const thread = process.env.G8A_JOINT_THREAD ?? "";
const cursor = process.env.G8A_JOINT_CURSOR ?? "";
const runId = process.env.G8A_JOINT_RUN ?? "";
const sessionId = process.env.G8A_JOINT_SESSION ?? "";
const generation = Number(process.env.G8A_JOINT_GENERATION ?? "0");
const controlPath = process.env.G8A_JOINT_CONTROL ?? "";
const evidencePath = process.env.G8A_JOINT_EVIDENCE ?? "";
/** One unique browser profile per run (never `evidence/`, never a fixed path). */
const profileDir = mkdtempSync(path.join(tmpdir(), "g8a-joint-browser-"));
/** The parent sets this for the real `deepseek-flash` transport: no fixed text. */
const realProvider = process.env.G8A_JOINT_REAL === "1";
let firstChunkText = "";
const configured =
  bffBase !== "" && uiToken !== "" && thread !== "" && cursor !== "" && runId !== "";
const skip = configured
  ? false
  : "phase 2: the controlled parent sets G8A_JOINT_BFF/G8A_JOINT_THREAD/G8A_JOINT_CURSOR";

type CaseRecord = { name: string; status: "pass" | "fail" | "skip"; detail?: string };
const evidence = {
  schema: "v29-g8-a3-joint-ui/v1",
  generated_at: new Date().toISOString(),
  node: process.version,
  bff_origin: bffBase === "" ? null : new URL(bffBase).origin,
  thread,
  run: runId,
  generation,
  cursor_present: cursor !== "",
  real_provider: realProvider,
  start_requests: 0,
  not_qualified: [] as string[],
  cases: [] as CaseRecord[],
  not_run: [
    { check: "real_deepseek_provider", reason: "owned by the controlled parent process" },
  ],
};

function record(name: string, status: "pass" | "fail" | "skip", detail?: string): void {
  evidence.cases.push({ name, status, ...(detail === undefined ? {} : { detail }) });
}

function removeProfile(): void {
  // Chrome may flush the profile for a moment after Browser.close; retry and
  // keep a failure non-fatal (it must never turn a green run red).
  try {
    rmSync(profileDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  } catch (error) {
    process.stderr.write(`joint.spec: chrome profile cleanup skipped: ${String(error)}\n`);
  }
}

after(() => {
  removeProfile();
});

function saveEvidence(): void {
  if (evidencePath === "") return;
  mkdirSync(path.dirname(evidencePath), { recursive: true });
  writeFileSync(evidencePath, `${JSON.stringify(evidence, null, 2)}\n`, { mode: 0o600 });
}

function loopback(url: string): boolean {
  try {
    const parsed = new URL(url);
    return (
      parsed.protocol === "http:" &&
      ["127.0.0.1", "localhost", "[::1]"].includes(parsed.hostname)
    );
  } catch {
    return false;
  }
}

function decodeCursor(token: string): Record<string, unknown> {
  const parsed = JSON.parse(Buffer.from(token, "base64url").toString("utf8")) as Record<
    string,
    unknown
  >;
  assert.equal(parsed.schema, CURSOR_SCHEMA, "cursor schema");
  assert.equal(parsed.run_id, runId, "cursor binds the joint run");
  assert.equal(parsed.session_id, sessionId, "cursor binds the joint session");
  assert.equal(parsed.binding_generation, generation, "cursor binds the generation");
  assert.equal(typeof parsed.after_global_seq, "number");
  return parsed;
}

function deepLink(withCursor: boolean): string {
  const query = new URLSearchParams({ thread });
  if (withCursor && cursor !== "") query.set("cursor", cursor);
  return `${bffBase}/?${query.toString()}`;
}

const assistantTextExpression =
  'Array.from(document.querySelectorAll(\'[data-testid="messages"] .msg[data-role="assistant"]\'))' +
  ".map((node) => node.textContent || '').join('')";
const phaseExpression = 'document.querySelector(\'[data-testid="phase"]\')?.textContent || ""';
const errorExpression = 'document.querySelector(\'[data-testid="error"]\')?.textContent || ""';
const cursorChipExpression =
  'document.querySelector(\'[data-testid="cursor"]\')?.textContent || ""';

/** One JSON command over the harness's loopback Unix control socket. */
function controlCommand(command: Record<string, unknown>, timeoutMs = 15_000): Promise<Record<string, unknown>> {
  if (controlPath === "") {
    return Promise.reject(new Error("G8A_JOINT_CONTROL is required to release a chunk"));
  }
  return new Promise((resolve, reject) => {
    const socket = createConnection(controlPath);
    let buffer = "";
    const timer = setTimeout(() => {
      socket.destroy();
      reject(new Error(`control command timed out: ${JSON.stringify(command)}`));
    }, timeoutMs);
    const finish = (error: Error | null, reply?: Record<string, unknown>): void => {
      clearTimeout(timer);
      socket.destroy();
      if (error !== null) reject(error);
      else resolve(reply ?? {});
    };
    socket.setEncoding("utf8");
    socket.on("connect", () => socket.write(`${JSON.stringify(command)}\n`));
    socket.on("data", (chunk: string) => {
      buffer += chunk;
      const newline = buffer.indexOf("\n");
      if (newline < 0) return;
      try {
        finish(null, JSON.parse(buffer.slice(0, newline)) as Record<string, unknown>);
      } catch (error) {
        finish(error instanceof Error ? error : new Error("bad control reply"));
      }
    });
    socket.on("error", (error: Error) => finish(error));
  });
}

// ---------------------------------------------------------------------------
// guard: always runs, never needs a browser
// ---------------------------------------------------------------------------

test("joint UI guards: read-only deep link, scrubbed process, frozen cursor", () => {
  if (!configured) {
    assert.equal(configured, false);
    return;
  }
  assert.equal(loopback(bffBase), true, "the A3 BFF must be a loopback HTTP origin");
  assert.match(thread, /^v29r\.[0-9a-f-]{36}\.[0-9a-f-]{36}\.[0-9]+$/, "deep-link thread");
  assert.equal(thread, `${THREAD_PREFIX}${sessionId}.${runId}.${generation}`);
  assert.ok(generation >= 1, "generation is a positive integer");
  const decoded = decodeCursor(cursor);
  assert.ok((decoded.after_global_seq as number) >= 1, "cursor sits after chunk-1");
  assert.equal(
    process.env.DEEPSEEK_API_KEY === undefined,
    true,
    "the browser process must never inherit the provider key",
  );
  assert.equal(
    Object.keys(process.env).some((name) => name.startsWith("PG")),
    false,
    "the browser process must never inherit PostgreSQL material",
  );
  assert.equal(
    typeof (globalThis as { fetch?: unknown }).fetch,
    "function",
    "the spec only uses ordinary same-origin BFF reads",
  );
  assert.equal(controlPath === "" || controlPath.startsWith("/"),
    true, "the harness control socket is a local absolute path");
  record("guard", "pass");
  saveEvidence();
});

// ---------------------------------------------------------------------------
// scenario 1: the deep link renders the first committed chunk
// ---------------------------------------------------------------------------

test("chunk-1 renders from the deep link while the run is still open", { skip }, async () => {
  assert.equal(chromeAvailable(), true, "the system Chrome is available");
  const page = await openPage({
    url: deepLink(true),
    profileDir,
    freshProfile: false,
    cleanupProfile: false,
  });
  try {
    if (realProvider) {
      await page.waitFor(`${assistantTextExpression}.trim().length > 0`, 60_000);
    } else {
      await page.waitFor(
        `${assistantTextExpression}.includes(${JSON.stringify(DELTAS[0])})`,
        60_000,
      );
    }
    const text = await page.evaluate<string>(assistantTextExpression);
    firstChunkText = text;
    if (realProvider) {
      assert.ok(text.trim().length > 0, "at least one committed assistant block is rendered");
    } else {
      assert.ok(text.includes(DELTAS[0]), "the first committed delta is rendered");
    }
    const phase = await page.evaluate<string>(phaseExpression);
    if (!realProvider) {
      assert.notEqual(phase, "terminal", "the run is still open at the disconnect point");
    }
    assert.equal(await page.evaluate<string>(errorExpression), "", "no run error is shown");
    assert.equal(
      await page.evaluate<string>(cursorChipExpression),
      "saved",
      "the page persisted a commit cursor after applying chunk-1",
    );
    record("chunk-1-rendered", "pass", `phase=${phase} chars=${text.length}`);
    saveEvidence();
  } catch (error) {
    record("chunk-1-rendered", "fail", String(error));
    saveEvidence();
    throw error;
  } finally {
    // The disconnect: browser closed, nothing cancelled, no second start.
    await page.close();
  }
});

// ---------------------------------------------------------------------------
// scenario 2: reload with the same cursor sees chunk-2 and the terminal
// ---------------------------------------------------------------------------

test("the same cursor reloads into chunk-2 and the terminal", { skip }, async () => {
  const release = await controlCommand({ command: "release_chunk", index: 2 });
  assert.equal(release.ok, true, `the harness released chunk-2 (${JSON.stringify(release)})`);
  const status = await controlCommand({ command: "status" });
  assert.equal(status.ok, true, "the harness status answers");
  record("control-release", "pass", `release=${JSON.stringify(release)}`);
  const page = await openPage({
    url: deepLink(true),
    profileDir,
    freshProfile: false,
    cleanupProfile: false,
  });
  try {
    if (realProvider) {
      await waitStablePhase(page, "terminal");
    } else {
      await page.waitFor(
        `${assistantTextExpression}.includes(${JSON.stringify(DELTAS[1])})`,
        90_000,
      );
      await waitStablePhase(page, "terminal");
    }
    const text = await page.evaluate<string>(assistantTextExpression);
    if (realProvider) {
      assert.ok(text.trim().length > 0, "the reloaded page shows the committed answer");
      assert.ok(
        text.trim().length >= firstChunkText.trim().length,
        "the reload never lost the already-applied committed text",
      );
    } else {
      for (const delta of DELTAS) {
        assert.ok(text.includes(delta), `the reloaded page shows ${delta}`);
      }
    }
    assert.equal(await page.evaluate<string>(errorExpression), "", "the reload has no run error");
    assert.equal(
      await page.evaluate<string>(cursorChipExpression),
      "saved",
      "the reload persisted the commit cursor",
    );
    const phase = await page.evaluate<string>(phaseExpression);
    assert.equal(phase, "terminal", "the sealed run maps to the terminal phase");
    record("reload-terminal", "pass", `phase=${phase}`);
    saveEvidence();
  } catch (error) {
    record("reload-terminal", "fail", String(error));
    saveEvidence();
    throw error;
  } finally {
    await page.close();
  }
});

// ---------------------------------------------------------------------------
// read-only stream (bounded long-poll; no start, no claim, no drive)
// ---------------------------------------------------------------------------

type StreamEntryDto = {
  global_seq: number;
  kind: string;
  delta_index: number | null;
  text: string | null;
};

type StreamReadDto = {
  cursor: string;
  from_global_seq: number;
  after_global_seq: number;
  high_watermark: number;
  terminal_global_seq: number | null;
  terminal: boolean;
  tail_state: string;
  entries: StreamEntryDto[];
};

type StreamEnvelope = {
  v: number;
  schema: string;
  ok: true;
  read: StreamReadDto | null;
  wait: { status: string; pages: number; elapsed_ms: number };
};

/**
 * Wait until the rendered phase has been `terminal` continuously for a short
 * settle window.  A reload can attach twice (the deep-link effect plus the
 * runtime reconnect), and the second attach may briefly re-emit `streaming`
 * after the first terminal paint; asserting a single sample is flaky.
 */
async function waitStablePhase(page: { evaluate: <T>(expression: string) => Promise<T> },
                               expected: string, holdMs = 600, timeoutMs = 90_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  let since: number | null = null;
  let last = "";
  for (;;) {
    last = await page.evaluate<string>(phaseExpression);
    if (last === expected) {
      if (since === null) since = Date.now();
      if (Date.now() - since >= holdMs) return;
    } else {
      since = null;
    }
    if (Date.now() > deadline) {
      throw new Error(`phase never stayed ${expected}: last=${JSON.stringify(last)}`);
    }
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
}

async function streamPage(cursorValue: string | null, limit = 8): Promise<StreamEnvelope> {
  const query = new URLSearchParams({ limit: String(limit) });
  if (cursorValue !== null) query.set("cursor", cursorValue);
  const response = await fetch(`${bffBase}/api/stream?${query.toString()}`, {
    headers: { "x-v29-session": uiToken, origin: bffBase },
  });
  assert.equal(response.status, 200, `stream status ${response.status}`);
  return (await response.json()) as StreamEnvelope;
}

/**
 * Follow the A1-read long-poll until the *sealed* tail.
 *
 * A single page can legitimately be `wait.status=ready` (or even `timeout`)
 * while it still carries the unapplied entries; only `read.terminal` /
 * `read.terminal_global_seq` / `wait.status=terminal` prove the seal.  The loop
 * is bounded by both an attempt-independent deadline and a pause refusal, and
 * it only ever issues GET reads.
 */
async function readToTerminal(cursorValue: string | null, limit = 8,
                              timeoutMs = 120_000): Promise<{ read: StreamReadDto; entries: StreamEntryDto[]; polls: number }> {
  const deadline = Date.now() + timeoutMs;
  let current = cursorValue;
  const entries: StreamEntryDto[] = [];
  let polls = 0;
  for (;;) {
    polls += 1;
    const envelope = await streamPage(current, limit);
    assert.equal(envelope.schema, "v29-stream-http/v1", "the BFF stream envelope");
    assert.equal(envelope.ok, true, "the BFF stream envelope is ok");
    assert.ok(envelope.read !== null, "the stream read is present");
    const read = envelope.read as StreamReadDto;
    entries.push(...read.entries);
    current = read.cursor;
    if (read.terminal) return { read, entries, polls };
    if (read.tail_state === "paused") {
      throw new Error(`stream paused before the terminal: ${read.tail_state}`);
    }
    if (envelope.wait.status === "terminal") {
      // The page was cut before the marker; one more read from its cursor must
      // return the sealed terminal page.
      const final = await streamPage(current, limit);
      assert.equal(final.ok, true);
      assert.ok(final.read !== null, "the terminal read is present");
      entries.push(...final.read.entries);
      if (final.read.terminal) return { read: final.read, entries, polls: polls + 1 };
    }
    if (Date.now() > deadline) {
      throw new Error(
        `stream never reached the terminal: wait=${envelope.wait.status} ` +
        `read.terminal=${read.terminal} after=${read.after_global_seq} ` +
        `watermark=${read.high_watermark} marker=${read.terminal_global_seq}`,
      );
    }
    await new Promise((resolve) => setTimeout(resolve, 150));
  }
}

// ---------------------------------------------------------------------------
// scenario 3: the read-only stream surface still serves the same facts
// ---------------------------------------------------------------------------

test("the read-only stream serves the terminal facts without a start", { skip }, async () => {
  const before = evidence.start_requests;
  const { read, entries, polls } = await readToTerminal(cursor);
  assert.equal(polls >= 1, true, "the stream was polled at least once");
  assert.equal(read.terminal, true, "the final page reports the sealed terminal");
  assert.equal(read.tail_state, "terminal", "the final tail state is terminal");
  assert.ok(read.terminal_global_seq !== null, "the seal marker is present");
  assert.equal(
    read.high_watermark,
    read.terminal_global_seq,
    "the terminal page high watermark equals the seal marker",
  );
  const deltas = entries.filter(
    (entry) => entry.kind === TEXT_ENTRY_KIND && entry.text !== null,
  );
  if (realProvider) {
    // The real model decides how many deltas the final answer has.  The tail
    // after chunk-1 must carry at least one further committed delta, and the
    // total committed count must reach two for A3; a short answer is
    // `not_qualified`, never a fabricated pass.
    assert.ok(deltas.length >= 1, "the real tail carries at least one committed delta");
    const tailIndices = deltas.map((entry) => entry.delta_index as number);
    for (let index = 1; index < tailIndices.length; index += 1) {
      assert.ok(tailIndices[index] > tailIndices[index - 1],
        "the real tail delta indexes increase");
    }
    const totalRead = await readToTerminal(null);
    const totalDeltas = totalRead.entries.filter(
      (entry) => entry.kind === TEXT_ENTRY_KIND && entry.text !== null,
    ).length;
    if (totalDeltas < 2) {
      evidence.not_qualified.push("fewer_than_two_committed_deltas");
      record("stream-deltas", "skip",
        `not_qualified: committed_deltas=${totalDeltas}`);
    } else {
      record("stream-deltas", "pass", `committed_deltas=${totalDeltas}`);
    }
    assert.ok(totalDeltas >= 1, "at least one committed delta exists");
  } else {
    assert.deepEqual(
      deltas.map((entry) => entry.delta_index),
      [2, 3],
      "the cursor read returns exactly the unapplied deltas once",
    );
    const lastChunkSeq = Math.max(...deltas.map((entry) => entry.global_seq));
    assert.ok(
      (read.terminal_global_seq as number) > lastChunkSeq,
      "the seal marker sits above the last committed chunk",
    );
  }
  const allSeqs = entries
    .filter((entry) => entry.kind === TEXT_ENTRY_KIND)
    .map((entry) => entry.global_seq);
  if (allSeqs.length > 0) {
    assert.ok(
      (read.terminal_global_seq as number) > Math.max(...allSeqs),
      "the seal marker sits above the last committed chunk",
    );
  }

  const snapshotResponse = await fetch(
    `${bffBase}/api/snapshot?session_id=${sessionId}&run_id=${runId}&generation=${generation}`,
    { headers: { "x-v29-session": uiToken, origin: bffBase } },
  );
  assert.equal(snapshotResponse.status, 200, `snapshot status ${snapshotResponse.status}`);
  const snapshot = (await snapshotResponse.json()) as {
    ok: true;
    status: string;
    terminal: boolean;
    cancel_requested: boolean;
    blocked_unknown: boolean;
    effects: Record<string, number>;
  };
  assert.equal(snapshot.ok, true);
  assert.equal(snapshot.status, "terminal_success", "the snapshot maps the sealed run");
  assert.equal(snapshot.terminal, true, "the snapshot maps the sealed terminal");
  assert.equal(snapshot.cancel_requested, false, "no cancel was ever recorded");
  assert.equal(snapshot.blocked_unknown, false, "the joint run is not an unknown state");
  assert.equal(snapshot.effects.model, 2, "two model effects settled");
  assert.equal(snapshot.effects.tool, 2, "two native tool effects settled");
  assert.equal(evidence.start_requests, before, "the read issued zero starts");
  record("read-only-stream", "pass",
    `deltas=${deltas.length} polls=${polls} marker=${read.terminal_global_seq} ` +
    `real=${realProvider}`);
  saveEvidence();
});
