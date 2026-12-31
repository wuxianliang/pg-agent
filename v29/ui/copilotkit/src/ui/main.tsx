/**
 * Minimal V29 chat UI on the pinned CopilotKit client class.
 *
 * It is deliberately small: one message list, one tool-status lane, one status
 * bar, one composer. What it must get right (and what the e2e asserts):
 *   - text comes only from committed stream entries (via the AG-UI projection);
 *   - the commit cursor and per-message cursors are persisted, and a reload
 *     reconnects with the saved cursor;
 *   - a reload never starts a second run;
 *   - non-success states are shown as such (no "已停止模型" style claims);
 *   - no reasoning, no internal evidence, no raw tool payloads are rendered.
 *
 * `CopilotChat` from `@copilotkit/react-ui` is the W2 upgrade; see README.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { CopilotKitCore } from "@copilotkit/core";

type Message = { id: string; role: string; content: string };
type ToolCard = { kind: string; effect_id: string | null; attempt: number | null; fence: number | null };
type RunBinding = { session_id: string; run_id: string; generation: number; thread_id: string };
type MessageCursor = { after_global_seq: number; cursor: string };

type UiSnapshot = {
  v: 1;
  client_session_key: string;
  run: RunBinding | null;
  cursor: string | null;
  message_cursors: Record<string, MessageCursor>;
};

type RuntimeState = {
  status: "booting" | "connected" | "connecting" | "error";
  phase: "idle" | "starting" | "attaching" | "streaming" | "terminal" | "paused" | "error";
  v29Status: string | null;
  tailState: string | null;
  debt: Record<string, number>;
  error: { code: string; message: string } | null;
  resyncHint: number | null;
};

const SNAPSHOT_KEY = "v29.ui.snapshot.v1";

function readSnapshot(): UiSnapshot | null {
  try {
    const raw = window.localStorage.getItem(SNAPSHOT_KEY);
    if (raw === null) return null;
    const parsed = JSON.parse(raw) as UiSnapshot;
    if (parsed.v !== 1 || typeof parsed.client_session_key !== "string") return null;
    return parsed;
  } catch {
    return null;
  }
}

function writeSnapshot(snapshot: UiSnapshot): void {
  try {
    window.localStorage.setItem(SNAPSHOT_KEY, JSON.stringify(snapshot));
  } catch {
    /* storage may be unavailable; the run itself is unaffected */
  }
}

function b64url(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function startThreadId(clientSessionKey: string): string {
  return `v29n.${b64url(clientSessionKey)}`;
}

/**
 * `?thread=v29r.<session>.<run>.<generation>` opens a known run without a local
 * snapshot: the page rebuilds from the authorized start. Any other query leaves
 * the stored snapshot (or a fresh thread) in charge.
 */
function deepLinkedSnapshot(): UiSnapshot {
  const stored = readSnapshot() ?? {
    v: 1 as const,
    client_session_key: `ui-${crypto.randomUUID()}`,
    run: null,
    cursor: null,
    message_cursors: {},
  };
  const thread = new URLSearchParams(window.location.search).get("thread");
  if (thread === null || !thread.startsWith("v29r.")) return stored;
  const parts = thread.slice("v29r.".length).split(".");
  if (parts.length !== 3) return stored;
  const [sessionId, runId, generation] = parts;
  if (!/^\d{1,9}$/.test(generation ?? "")) return stored;
  return {
    ...stored,
    run: { session_id: sessionId, run_id: runId, generation: Number(generation), thread_id: thread },
    cursor: null,
    message_cursors: {},
  };
}

const boot = (): { token: string; title: string } => {
  const injected = (window as unknown as { __V29__?: { session?: string; title?: string } }).__V29__;
  return {
    token: injected?.session ?? "",
    title: injected?.title ?? "V29 Agent",
  };
};

function App(): React.ReactElement {
  const { token, title } = boot();
  const snapshotRef = useRef<UiSnapshot>(deepLinkedSnapshot());
  const coreRef = useRef<CopilotKitCore | null>(null);
  const agentRef = useRef<unknown>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [toolCards, setToolCards] = useState<ToolCard[]>([]);
  const [run, setRun] = useState<RunBinding | null>(snapshotRef.current.run);
  const [runtime, setRuntime] = useState<RuntimeState>({
    status: "booting",
    phase: "idle",
    v29Status: null,
    tailState: null,
    debt: {},
    error: null,
    resyncHint: null,
  });
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);

  const persist = useCallback((mutate: (snapshot: UiSnapshot) => void) => {
    const next = structuredClone(snapshotRef.current);
    mutate(next);
    snapshotRef.current = next;
    writeSnapshot(next);
  }, []);

  const paint = useCallback((agent: Message[]) => {
    setMessages(agent.map((message) => ({ id: message.id, role: message.role, content: message.content })));
  }, []);

  const attachCore = useCallback(async () => {
    const core = new CopilotKitCore({
      runtimeUrl: `${window.location.origin}/api/copilotkit`,
      headers: { "x-v29-session": token },
      properties: snapshotRef.current.cursor === null ? {} : { __v29Cursor: snapshotRef.current.cursor },
    });
    coreRef.current = core;
    // Await the runtime handshake without a polling loop: a timer spin would
    // burn a headless browser's virtual-time budget before the first paint.
    const connected = await new Promise<boolean>((resolve) => {
      if (core.runtimeConnectionStatus === "connected") {
        resolve(true);
        return;
      }
      const subscription = core.subscribe({
        onRuntimeConnectionStatusChanged: () => {
          if (core.runtimeConnectionStatus === "connected") {
            subscription.unsubscribe();
            resolve(true);
          } else if (core.runtimeConnectionStatus === "error") {
            subscription.unsubscribe();
            resolve(false);
          }
        },
      });
      core.connect();
    });
    if (!connected) {
      setRuntime((state) => ({ ...state, status: "error", error: { code: "runtime", message: "runtime connection failed" } }));
      return null;
    }
    setRuntime((state) => ({ ...state, status: "connected" }));
    const agent = (core.agents as Record<string, unknown>)["v29"] as
      | {
          threadId: string;
          messages: Message[];
          subscribe: (subscriber: Record<string, unknown>) => { unsubscribe: () => void };
        }
      | undefined;
    if (agent === undefined) {
      setRuntime((state) => ({ ...state, status: "error", error: { code: "runtime", message: "no agent advertised" } }));
      return null;
    }
    agentRef.current = agent;
    agent.subscribe({
      onMessagesChanged: ({ messages: next }: { messages: Message[] }) => paint(next),
      onCustomEvent: ({ event }: { event: { name: string; value: Record<string, unknown> } }) => {
        const value = event.value ?? {};
        if (event.name === "v29.cursor") {
          const cursor = typeof value.cursor === "string" ? value.cursor : null;
          const seq = typeof value.after_global_seq === "number" ? value.after_global_seq : null;
          const messageId = typeof value.message_id === "string" ? value.message_id : null;
          if (cursor !== null && seq !== null) {
            persist((snapshot) => {
              snapshot.cursor = cursor;
              if (messageId !== null) snapshot.message_cursors[messageId] = { after_global_seq: seq, cursor };
            });
          }
        } else if (event.name === "v29.run") {
          if (typeof value.thread_id === "string" && typeof value.session_id === "string" && typeof value.run_id === "string") {
            const binding: RunBinding = {
              session_id: value.session_id,
              run_id: value.run_id,
              generation: typeof value.generation === "number" ? value.generation : 0,
              thread_id: value.thread_id,
            };
            setRun(binding);
            persist((snapshot) => {
              snapshot.run = binding;
            });
          }
        } else if (event.name === "v29.state") {
          setRuntime((state) => ({
            ...state,
            v29Status: typeof value.status === "string" ? value.status : state.v29Status,
            tailState: typeof value.tail_state === "string" ? value.tail_state : state.tailState,
            debt: (value.debt as Record<string, number> | undefined) ?? state.debt,
            phase: value.tail_state === "terminal" ? "terminal" : value.tail_state === "paused" ? "paused" : "streaming",
          }));
        } else if (event.name === "v29.tool_status") {
          setToolCards((cards) => [
            ...cards,
            {
              kind: typeof value.kind === "string" ? value.kind : "tool",
              effect_id: typeof value.effect_id === "string" ? value.effect_id : null,
              attempt: typeof value.attempt === "number" ? value.attempt : null,
              fence: typeof value.fence === "number" ? value.fence : null,
            },
          ]);
        } else if (event.name === "v29.resync") {
          setRuntime((state) => ({
            ...state,
            resyncHint: typeof value.hint_after_global_seq === "number" ? value.hint_after_global_seq : null,
          }));
        }
      },
      onRunErrorEvent: ({ event }: { event: { message?: string; code?: string } }) => {
        setRuntime((state) => ({
          ...state,
          phase: "error",
          error: { code: event.code ?? "RUN_ERROR", message: event.message ?? "run failed" },
        }));
      },
    });
    setReady(true);
    return agent;
  }, [paint, persist, token]);

  // Attach once: read-only reconnect when a run is known, otherwise stay on the
  // start thread and wait for the composer.
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const agent = await attachCore();
      if (agent === null || cancelled) return;
      const snapshot = snapshotRef.current;
      if (snapshot.run !== null) {
        agent.threadId = snapshot.run.thread_id;
        setBusy(true);
        setRuntime((state) => ({ ...state, phase: "attaching" }));
        await coreRef.current?.connectAgent({ agent: agent as never });
        if (cancelled) return;
        setBusy(false);
        return;
      }
      agent.threadId = startThreadId(snapshot.client_session_key);
      // Nothing to attach to yet: no connect, no start.
      persist((next) => {
        next.cursor = null;
      });
    })();
    return () => {
      cancelled = true;
    };
  }, [attachCore, persist]);

  const send = useCallback(async () => {
    const text = draft.trim();
    if (text === "" || busy) return;
    setBusy(true);
    setRuntime((state) => ({ ...state, phase: "starting", error: null }));
    setToolCards([]);
    try {
      const agent = agentRef.current as
        | { threadId: string; setMessages: (messages: Message[]) => void; messages: Message[] }
        | null;
      const core = coreRef.current;
      if (agent === null || core === null) throw new Error("runtime not ready");
      // A fresh message starts a fresh view of the run: drop the old cursor so
      // the attach path rebuilds from the authorized start.
      persist((snapshot) => {
        snapshot.cursor = null;
        snapshot.message_cursors = {};
      });
      core.setProperties({ __v29RequestKey: `ui-${crypto.randomUUID()}` });
      agent.threadId = startThreadId(snapshotRef.current.client_session_key);
      agent.setMessages([{ id: `user-${crypto.randomUUID()}`, role: "user", content: text }]);
      setDraft("");
      await core.runAgent({ agent: agent as never });
    } catch (error) {
      setRuntime((state) => ({
        ...state,
        phase: "error",
        error: { code: "ui", message: error instanceof Error ? error.message : String(error) },
      }));
    } finally {
      setBusy(false);
    }
  }, [busy, draft, persist]);

  const terminal = runtime.phase === "terminal" || runtime.phase === "paused" || runtime.phase === "error";

  // Test hook (inert without the query parameter): the e2e drives one send
  // through the same `send()` path the button uses, because headless Chrome's
  // --dump-dom cannot type into the composer.
  const autoSent = useRef(false);
  useEffect(() => {
    if (autoSent.current || run !== null || snapshotRef.current.run !== null) return;
    const text = new URLSearchParams(window.location.search).get("send");
    if (text === null || text.trim() === "") return;
    autoSent.current = true;
    setDraft(text);
  }, [run]);
  useEffect(() => {
    if (ready && autoSent.current && draft !== "" && !busy && run === null && snapshotRef.current.run === null) {
      void send();
    }
  }, [busy, draft, ready, run, send]);

  return (
    <div className="app">
      <div className="bar">
        <span className="dot" data-state={runtime.status} />
        <strong>{title}</strong>
        <span data-testid="phase">{runtime.phase}</span>
        <span data-testid="v29-status">{runtime.v29Status ?? "-"}</span>
        <span data-testid="cursor">{snapshotRef.current.cursor === null ? "-" : "saved"}</span>
      </div>
      {run !== null ? (
        <div className="status" data-testid="run">
          run {run.run_id.slice(0, 8)} · gen {run.generation}
        </div>
      ) : null}
      <div className="msgs" data-testid="messages">
        {messages.length === 0 ? <div className="status">尚无已提交文本</div> : null}
        {messages.map((message) => (
          <div className="msg" key={message.id} data-role={message.role} data-message-id={message.id}>
            {message.content}
          </div>
        ))}
      </div>
      {toolCards.length > 0 ? (
        <div className="status" data-testid="tools">
          {toolCards.map((card, index) => (
            <div className="tool" key={`${card.kind}-${String(index)}`}>
              {card.kind}
              {card.effect_id === null ? "" : ` · effect ${card.effect_id.slice(0, 8)}`}
              {card.attempt === null ? "" : ` · attempt ${card.attempt}`}
            </div>
          ))}
        </div>
      ) : null}
      {Object.keys(runtime.debt).length > 0 ? (
        <div className="status" data-testid="debt">
          debt {JSON.stringify(runtime.debt)}
        </div>
      ) : null}
      {runtime.error !== null ? (
        <div className="err" data-testid="error">
          {runtime.error.code}: {runtime.error.message}
        </div>
      ) : null}
      {runtime.resyncHint !== null ? (
        <div className="status" data-testid="resync">
          cursor expired, retry after {runtime.resyncHint}
        </div>
      ) : null}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void send();
        }}
      >
        <textarea
          data-testid="composer"
          value={draft}
          placeholder="输入消息后发送（首版单 run）"
          onChange={(event) => setDraft(event.target.value)}
          disabled={busy || (run !== null && !terminal)}
        />
        <button type="submit" data-testid="send" disabled={busy || draft.trim() === "" || (run !== null && !terminal)}>
          {busy ? "…" : "发送"}
        </button>
      </form>
    </div>
  );
}

createRoot(document.getElementById("root") as HTMLElement).render(<App />);
