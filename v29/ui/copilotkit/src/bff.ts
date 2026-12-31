/**
 * The V29 G8-A loopback BFF.
 *
 * Two surfaces on one origin:
 *   /api/copilotkit/**  the pinned CopilotKit runtime (AG-UI transport), driven
 *                       by the read-only `V29AgentRunner`;
 *   /api/{start,snapshot,stream}  thin authenticated proxies to the Python
 *                       control plane, for the UI's own status panels and for
 *                       diagnostics.
 *
 * The browser gets one opaque session token, injected into the page it already
 * received from this origin. It never sees the control token, the principal,
 * the upstream URL or any provider material.
 */

import http from "node:http";
import type { IncomingMessage, ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import { readFileSync } from "node:fs";
import path from "node:path";

import { AbstractAgent } from "@ag-ui/client";
import type { BaseEvent } from "@ag-ui/core";
import { CopilotRuntime, createCopilotRuntimeHandler } from "@copilotkit/runtime/v2";
import { Observable } from "rxjs";

import { gate, unauthorized } from "./auth.ts";
import { ControlClient, ControlError, type ControlConfig } from "./control.ts";
import { V29AgentRunner } from "./runner.ts";
import type { BffConfig } from "./config.ts";

export type BffAsset = { contentType: string; body: string | Buffer };

/** Server-side registration only; `run`/`connect` are owned by the runner. */
export class V29BridgeAgent extends AbstractAgent {
  constructor(agentId = "v29") {
    super({ agentId, description: "V29 committed-fact agent (read-only bridge)" });
  }

  run(): Observable<BaseEvent> {
    return new Observable<BaseEvent>((subscriber) => {
      subscriber.error(new Error("V29BridgeAgent.run must not be called; the runner owns the run path"));
    });
  }

  connect(): Observable<BaseEvent> {
    return new Observable<BaseEvent>((subscriber) => {
      subscriber.error(new Error("V29BridgeAgent.connect must not be called; the runner owns connect"));
    });
  }
}

export type Bff = {
  url: string;
  origin: string;
  sessionToken: string;
  runner: V29AgentRunner;
  control: ControlClient;
  agent: V29BridgeAgent;
  requests: Array<{ method: string; path: string; status: number; rewritten: boolean }>;
  close: () => Promise<void>;
};

export type CreateBffInput = {
  config: BffConfig;
  control?: ControlClient;
  /** In-memory assets; when absent, `config.uiDir` is read from disk. */
  assets?: Record<string, BffAsset>;
  /** Override the upstream control client config (tests point it at a mock). */
  controlConfig?: Partial<ControlConfig>;
};

const MAX_BODY_BYTES = 256 * 1024;

function errorStatus(code: string): number {
  switch (code) {
    case "invalid_args":
    case "invalid_request":
    case "invalid_cursor":
      return 400;
    case "unauthenticated":
      return 401;
    case "not_found_or_denied":
    case "binding_mismatch":
      return 403;
    case "cursor_expired":
    case "stale_generation":
    case "request_conflict":
    case "session_exists":
      return 409;
    case "reader_unavailable":
    case "subscription_limit":
    case "upstream_unreachable":
      return 503;
    default:
      return 502;
  }
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function controlFailure(error: unknown): Response {
  if (error instanceof ControlError) {
    const status = errorStatus(error.code);
    const payload: Record<string, unknown> = {
      v: 1,
      ok: false,
      error: { code: error.code, status, retryable: error.retryable },
    };
    if (error.hintAfterGlobalSeq !== null) payload.hint_after_global_seq = error.hintAfterGlobalSeq;
    return json(status, payload);
  }
  return json(502, { v: 1, ok: false, error: { code: "internal", status: 502, retryable: false } });
}

function exactKeys(value: unknown, keys: readonly string[]): Record<string, string> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new ControlError({ code: "invalid_args" });
  }
  const record = value as Record<string, unknown>;
  for (const key of Object.keys(record)) {
    if (!keys.includes(key)) throw new ControlError({ code: "invalid_args" });
  }
  const result: Record<string, string> = {};
  for (const key of keys) {
    const item = record[key];
    if (typeof item !== "string" || item.length === 0 || item.length > 4096) {
      throw new ControlError({ code: "invalid_args" });
    }
    result[key] = item;
  }
  return result;
}

async function readBody(req: IncomingMessage): Promise<Buffer> {
  const chunks: Buffer[] = [];
  let length = 0;
  for await (const chunk of req) {
    const buffer = chunk as Buffer;
    length += buffer.length;
    if (length > MAX_BODY_BYTES) throw new ControlError({ code: "invalid_args" });
    chunks.push(buffer);
  }
  return Buffer.concat(chunks);
}

function digits(value: string | null, max: number): number | undefined {
  if (value === null || value === "") return undefined;
  if (!/^[0-9]{1,9}$/.test(value)) throw new ControlError({ code: "invalid_args" });
  const parsed = Number(value);
  if (parsed > max) throw new ControlError({ code: "invalid_args" });
  return parsed;
}

export async function createBff(input: CreateBffInput): Promise<Bff> {
  const { config } = input;
  const control =
    input.control ??
    new ControlClient({
      baseUrl: config.controlUrl,
      streamUrl: config.streamUrl,
      token: config.controlToken,
      principal: config.principal,
      ...input.controlConfig,
    });
  const runner = new V29AgentRunner(control);
  const agent = new V29BridgeAgent("v29");
  const runtime = new CopilotRuntime({ agents: { v29: agent }, runner });
  const copilot = createCopilotRuntimeHandler({ runtime, basePath: "/api/copilotkit" });
  const requests: Bff["requests"] = [];

  const server = http.createServer((req, res) => {
    void handle(req, res).catch(() => {
      if (!res.headersSent) {
        res.writeHead(500, { "content-type": "application/json" });
        res.end(JSON.stringify({ v: 1, ok: false, error: { code: "internal", status: 500 } }));
      } else {
        res.end();
      }
    });
  });

  function originOf(): string {
    const address = server.address();
    if (address === null) return "http://127.0.0.1";
    return `http://127.0.0.1:${(address as AddressInfo).port}`;
  }

  async function handle(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const url = new URL(req.url ?? "/", "http://127.0.0.1");
    const method = (req.method ?? "GET").toUpperCase();
    const origin = originOf();
    const assets = input.assets ?? loadAssets(config, () => origin);

    if ((method === "GET" || method === "HEAD") && assets[url.pathname] !== undefined) {
      const asset = assets[url.pathname];
      const body = Buffer.isBuffer(asset.body) ? asset.body : Buffer.from(asset.body, "utf8");
      res.writeHead(200, {
        "content-type": asset.contentType,
        "content-length": body.length,
        "cache-control": "no-store",
      });
      res.end(body);
      requests.push({ method, path: url.pathname, status: 200, rewritten: false });
      return;
    }

    if (!url.pathname.startsWith("/api/")) {
      res.writeHead(404, { "content-type": "application/json" });
      res.end(JSON.stringify({ v: 1, ok: false, error: { code: "not_found", status: 404 } }));
      return;
    }

    const headers = new Headers();
    for (const [key, value] of Object.entries(req.headers)) {
      if (typeof value === "string") headers.set(key, value);
      else if (Array.isArray(value)) headers.set(key, value.join(", "));
    }
    const verdict = gate({ method, headers, origin, sessionToken: config.sessionToken });
    if (!verdict.ok) {
      const payload = unauthorized(verdict.code, verdict.reason);
      res.writeHead(verdict.status, { "content-type": "application/json", "cache-control": "no-store" });
      res.end(JSON.stringify(payload));
      requests.push({ method, path: url.pathname, status: verdict.status, rewritten: false });
      return;
    }

    const body = method === "GET" || method === "HEAD" ? Buffer.alloc(0) : await readBody(req);

    if (url.pathname === "/api/copilotkit" || url.pathname.startsWith("/api/copilotkit/")) {
      let payload = body;
      let rewritten = false;
      if (method === "POST" && /\/agent\/[^/]+\/connect$/.test(url.pathname) && body.length > 0) {
        // The OSS client does not populate `lastSeenEventId`; the UI carries its
        // cursor in `forwardedProps.__v29Cursor`. Move it to the field the
        // runtime forwards to `runner.connect`.
        let parsed: Record<string, unknown> | null = null;
        try {
          parsed = JSON.parse(body.toString("utf8")) as Record<string, unknown>;
        } catch {
          parsed = null;
        }
        const forwarded = parsed?.forwardedProps as Record<string, unknown> | undefined;
        const cursor = forwarded?.__v29Cursor;
        if (parsed !== null && typeof cursor === "string") {
          payload = Buffer.from(JSON.stringify({ ...parsed, lastSeenEventId: cursor }), "utf8");
          rewritten = true;
        }
      }
      const nextHeaders = new Headers(headers);
      nextHeaders.delete("content-length");
      const request = new Request(`${origin}${url.pathname}${url.search}`, {
        method,
        headers: nextHeaders,
        ...(payload.length === 0 ? {} : { body: payload }),
      });
      await sendResponse(res, await copilot(request), requests, method, url.pathname, rewritten);
      return;
    }

    if (url.pathname === "/api/start" && method === "POST") {
      try {
        const parsed = JSON.parse(body.toString("utf8")) as unknown;
        const fields = exactKeys(parsed, ["client_session_key", "request_key", "text"]);
        const started = await control.start({
          clientSessionKey: fields.client_session_key,
          requestKey: fields.request_key,
          text: fields.text,
        });
        await sendResponse(res, json(200, started), requests, method, url.pathname, false);
      } catch (error) {
        await sendResponse(res, controlFailure(error), requests, method, url.pathname, false);
      }
      return;
    }

    if (url.pathname === "/api/snapshot" && method === "GET") {
      try {
        const sessionId = url.searchParams.get("session_id");
        const runId = url.searchParams.get("run_id");
        const generation = url.searchParams.get("generation");
        if (sessionId === null || runId === null || generation === null || !/^[0-9]{1,9}$/.test(generation)) {
          throw new ControlError({ code: "invalid_args" });
        }
        const snapshot = await control.snapshot({ sessionId, runId, generation: Number(generation) });
        await sendResponse(res, json(200, snapshot), requests, method, url.pathname, false);
      } catch (error) {
        await sendResponse(res, controlFailure(error), requests, method, url.pathname, false);
      }
      return;
    }

    if (url.pathname === "/api/stream" && method === "GET") {
      try {
        const response = await control.stream({
          cursor: url.searchParams.get("cursor"),
          limit: digits(url.searchParams.get("limit"), 500),
          maxBytes: digits(url.searchParams.get("max_bytes"), 8 * 1024 * 1024),
          timeoutMs: digits(url.searchParams.get("timeout_ms"), 25_000),
        });
        await sendResponse(res, json(200, response), requests, method, url.pathname, false);
      } catch (error) {
        await sendResponse(res, controlFailure(error), requests, method, url.pathname, false);
      }
      return;
    }

    res.writeHead(404, { "content-type": "application/json" });
    res.end(JSON.stringify({ v: 1, ok: false, error: { code: "not_found", status: 404 } }));
    requests.push({ method, path: url.pathname, status: 404, rewritten: false });
  }

  await new Promise<void>((resolve) => server.listen(config.port, config.host, resolve));
  const { port } = server.address() as AddressInfo;
  const origin = `http://127.0.0.1:${port}`;

  return {
    url: origin,
    origin,
    sessionToken: config.sessionToken,
    runner,
    control,
    agent,
    requests,
    close: async () => {
      const closed = new Promise<void>((resolve) => server.close(() => resolve()));
      server.closeAllConnections();
      await closed;
    },
  };
}

async function sendResponse(
  res: ServerResponse,
  response: Response,
  requests: Bff["requests"],
  method: string,
  pathname: string,
  rewritten: boolean,
): Promise<void> {
  requests.push({ method, path: pathname, status: response.status, rewritten });
  const headers: Record<string, string> = {};
  response.headers.forEach((value, key) => {
    if (key === "content-encoding" || key === "transfer-encoding") return;
    headers[key] = value;
  });
  res.writeHead(response.status, headers);
  if (response.body === null) {
    res.end();
    return;
  }
  const reader = response.body.getReader();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    if (!res.write(Buffer.from(value))) {
      await new Promise<void>((resolve) => res.once("drain", () => resolve()));
    }
  }
  res.end();
}

function loadAssets(config: BffConfig, _origin: () => string): Record<string, BffAsset> {
  if (config.uiDir === null) return {};
  const read = (name: string): Buffer => readFileSync(path.join(config.uiDir as string, name));
  const html = read("index.html")
    .toString("utf8")
    .replaceAll("__V29_SESSION_TOKEN__", config.sessionToken)
    .replaceAll("__V29_TITLE__", config.title);
  return {
    "/": { contentType: "text/html; charset=utf-8", body: html },
    "/index.html": { contentType: "text/html; charset=utf-8", body: html },
    "/client.js": { contentType: "text/javascript; charset=utf-8", body: read("client.js") },
  };
}
