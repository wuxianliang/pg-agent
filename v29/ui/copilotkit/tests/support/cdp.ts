/**
 * Minimal Chrome DevTools Protocol driver (no Playwright, no downloaded
 * browser): launch the system Chrome headless, attach to one page, poll an
 * expression, then read the DOM.
 *
 * `--dump-dom` + `--virtual-time-budget` fast-forwards timers and therefore
 * races async network flows; a real CDP session can wait for a condition.
 */

import { spawn, type ChildProcess } from "node:child_process";
import { createServer } from "node:net";
import { existsSync, readFileSync, rmSync } from "node:fs";
import path from "node:path";

export type Page = {
  evaluate: <T>(expression: string) => Promise<T>;
  waitFor: (expression: string, timeoutMs?: number) => Promise<void>;
  html: () => Promise<string>;
  close: () => Promise<void>;
};

type CdpResponse = { id?: number; result?: unknown; error?: { message?: string }; sessionId?: string };

const CHROME_DEFAULT = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";

export function chromePath(): string {
  return process.env.V29_CHROME ?? CHROME_DEFAULT;
}

export function chromeAvailable(): boolean {
  return existsSync(chromePath());
}

async function waitForFile(file: string, timeoutMs: number): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (!existsSync(file)) {
    if (Date.now() > deadline) throw new Error(`chrome did not publish ${file}`);
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
}

class Cdp {
  private ws: WebSocket;
  private nextId = 1;
  private pending = new Map<number, (value: CdpResponse) => void>();
  private sessionId: string | null = null;

  constructor(ws: WebSocket) {
    this.ws = ws;
  }

  static async connect(url: string): Promise<Cdp> {
    // The DevTools endpoint publishes its port slightly before the websocket
    // listener accepts connections, so retry the handshake with backoff.
    let lastError = "cdp socket failed";
    const deadline = Date.now() + 5_000;
    for (let attempt = 0; Date.now() < deadline; attempt += 1) {
      const ws = new WebSocket(url);
      const opened = await new Promise<boolean>((resolve) => {
        ws.addEventListener("open", () => resolve(true), { once: true });
        ws.addEventListener("error", () => resolve(false), { once: true });
        ws.addEventListener("close", () => resolve(false), { once: true });
      });
      if (opened) return Cdp.attach(ws);
      lastError = `cdp socket failed after ${attempt + 1} attempts`;
      await new Promise((resolve) => setTimeout(resolve, 25));
    }
    throw new Error(lastError);
  }

  private static attach(ws: WebSocket): Cdp {
    const cdp = new Cdp(ws);
    ws.addEventListener("message", (event: MessageEvent) => {
      const payload = JSON.parse(String(event.data)) as CdpResponse;
      if (payload.id === undefined) return;
      const resolve = cdp.pending.get(payload.id);
      cdp.pending.delete(payload.id);
      resolve?.(payload);
    });
    return cdp;
  }

  async send<T = unknown>(method: string, params: Record<string, unknown> = {}, sessionId?: string): Promise<T> {
    const id = this.nextId++;
    const message: Record<string, unknown> = { id, method, params };
    if (sessionId !== undefined) message.sessionId = sessionId;
    const response = await new Promise<CdpResponse>((resolve) => {
      this.pending.set(id, resolve);
      this.ws.send(JSON.stringify(message));
    });
    if (response.error !== undefined) throw new Error(`cdp ${method}: ${response.error.message ?? "failed"}`);
    return response.result as T;
  }

  setSession(sessionId: string): void {
    this.sessionId = sessionId;
  }

  async session<T = unknown>(method: string, params: Record<string, unknown> = {}): Promise<T> {
    if (this.sessionId === null) throw new Error("cdp session not attached");
    return this.send<T>(method, params, this.sessionId);
  }

  close(): void {
    try {
      this.ws.close();
    } catch {
      /* already closed */
    }
  }
}

async function freePort(): Promise<number> {
  return await new Promise<number>((resolve, reject) => {
    const server = createServer();
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = typeof address === "object" && address !== null ? address.port : 0;
      server.close(() => resolve(port));
    });
  });
}

export async function openPage(input: {
  url: string;
  profileDir: string;
  timeoutMs?: number;
  /** Drop the profile first; a reload test reuses the previous profile. */
  freshProfile?: boolean;
  /** Delete the profile when the page closes. */
  cleanupProfile?: boolean;
}): Promise<Page> {
  const timeoutMs = input.timeoutMs ?? 30_000;
  if (input.freshProfile !== false) rmSync(input.profileDir, { recursive: true, force: true });
  // A fixed, pre-probed port avoids Chrome's two-step DevToolsActivePort file
  // (and any stale copy of it) entirely.
  const debugPort = await freePort();
  const child: ChildProcess = spawn(
    chromePath(),
    [
      "--headless=new",
      "--disable-gpu",
      "--no-sandbox",
      "--disable-dev-shm-usage",
      "--remote-allow-origins=*",
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-extensions",
      "--disable-background-networking",
      `--remote-debugging-port=${debugPort}`,
      `--user-data-dir=${input.profileDir}`,
      "about:blank",
    ],
    { stdio: ["ignore", "ignore", "pipe"] },
  );
  let stderr = "";
  child.stderr?.setEncoding("utf8");
  child.stderr?.on("data", (chunk: string) => {
    if (stderr.length < 4_096) stderr += chunk;
  });

  try {
    return await drivePage({ input, child, debugPort, timeoutMs, cdpPortFile: "" });
  } catch (error) {
    try {
      if (!child.killed) child.kill("SIGKILL");
    } catch {
      /* already gone */
    }
    const detail = error instanceof Error ? error.message : String(error);
    const tail = stderr.replace(/\s+/g, " ").slice(0, 500);
    throw new Error(`${detail}${tail === "" ? "" : ` | chrome stderr: ${tail}`}`);
  }
}

async function drivePage(args: {
  input: { url: string; profileDir: string; cleanupProfile?: boolean };
  child: ChildProcess;
  debugPort: number;
  timeoutMs: number;
  cdpPortFile: string;
}): Promise<Page> {
  const { input, child, debugPort, timeoutMs } = args;
  const port = String(debugPort);
  let browserPath = "";
  const readyDeadline = Date.now() + Math.min(timeoutMs, 15_000);
  for (;;) {
    try {
      const response = await fetch(`http://127.0.0.1:${port}/json/version`);
      if (response.ok) {
        const version = (await response.json()) as { webSocketDebuggerUrl?: string };
        if (typeof version.webSocketDebuggerUrl === "string") {
          browserPath = new URL(version.webSocketDebuggerUrl).pathname;
          break;
        }
      }
    } catch {
      /* not listening yet */
    }
    if (Date.now() > readyDeadline) throw new Error(`chrome devtools endpoint never became ready (port ${port})`);
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  const cdp = await Cdp.connect(`ws://127.0.0.1:${port}${browserPath}`);
  // A socket that opens is not yet a usable session: prove the protocol answers.
  await cdp.send("Browser.getVersion");

  const { targetId } = await cdp.send<{ targetId: string }>("Target.createTarget", { url: input.url });
  const { sessionId } = await cdp.send<{ sessionId: string }>("Target.attachToTarget", {
    targetId,
    flatten: true,
  });
  cdp.setSession(sessionId);
  await cdp.session("Runtime.enable");

  const evaluate = async <T>(expression: string): Promise<T> => {
    const result = await cdp.session<{
      result: { value?: unknown; description?: string };
      exceptionDetails?: { text?: string };
    }>("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (result.exceptionDetails !== undefined) {
      throw new Error(`page error: ${result.exceptionDetails.text ?? "evaluation failed"}`);
    }
    return result.result.value as T;
  };

  const waitFor = async (expression: string, waitMs = timeoutMs): Promise<void> => {
    const deadline = Date.now() + waitMs;
    for (;;) {
      const ok = await evaluate<boolean>(`Boolean(${expression})`);
      if (ok) return;
      if (Date.now() > deadline) {
        const state = await evaluate<Record<string, unknown>>(
          "({ title: document.title, text: document.body.innerText.slice(0, 400) })",
        );
        throw new Error(`timed out waiting for ${expression}; page=${JSON.stringify(state)}`);
      }
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
  };

  return {
    evaluate,
    waitFor,
    html: () => evaluate<string>("document.documentElement.outerHTML"),
    close: async () => {
      try {
        await cdp.send("Browser.close");
      } catch {
        /* the browser may exit before answering */
      }
      cdp.close();
      try {
        if (!child.killed) child.kill("SIGKILL");
      } catch {
        /* already gone */
      }
      await new Promise<void>((resolve) => {
        if (child.exitCode !== null) return resolve();
        child.once("exit", () => resolve());
        setTimeout(() => resolve(), 3_000);
      });
      if (input.cleanupProfile !== false) {
        try {
          rmSync(input.profileDir, { recursive: true, force: true });
        } catch {
          /* Chrome may still be flushing; the build dir is gitignored */
        }
      }
    },
  };
}
