/**
 * Shared e2e harness: mock A1 control plane + real BFF + the pinned browser
 * client class, all over loopback.
 */

import { CopilotKitCore } from "@copilotkit/core";

import { threadIdForStart } from "../../src/agui.ts";
import { createBff, type Bff, type BffAsset } from "../../src/bff.ts";
import type { BffConfig } from "../../src/config.ts";
import { MockA1 } from "./mock-a1.ts";

export const UI_SESSION_TOKEN = "test-ui-session-token";

export type Harness = {
  mock: MockA1;
  bff: Bff;
  core: CopilotKitCore;
  agent: ClientAgent;
  close: () => Promise<void>;
};

export type ClientAgent = {
  threadId: string;
  messages: Array<{ id: string; role: string; content: string }>;
  state: Record<string, unknown>;
  subscribe: (subscriber: Record<string, unknown>) => { unsubscribe: () => void };
  detachActiveRun: () => Promise<void>;
  setMessages: (messages: unknown[]) => void;
  setState: (state: Record<string, unknown>) => void;
};

export function makeConfig(input: {
  controlUrl: string;
  streamUrl?: string;
  sessionToken?: string;
  port?: number;
}): BffConfig {
  return {
    host: "127.0.0.1",
    port: input.port ?? 0,
    controlUrl: input.controlUrl,
    streamUrl: input.streamUrl ?? input.controlUrl,
    controlToken: "test-control-token",
    principal: "local-owner",
    sessionToken: input.sessionToken ?? UI_SESSION_TOKEN,
    uiDir: null,
    title: "V29 Agent Test",
  };
}

export async function waitConnected(core: CopilotKitCore, timeoutMs = 5_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  core.connect();
  while (core.runtimeConnectionStatus !== "connected") {
    if (Date.now() > deadline) throw new Error(`runtime did not connect: ${core.runtimeConnectionStatus}`);
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
}

export function agentOf(core: CopilotKitCore, threadId?: string): ClientAgent {
  const agent = (core.agents as Record<string, unknown>)["v29"] as ClientAgent | undefined;
  if (agent === undefined) throw new Error("runtime did not advertise the v29 agent");
  if (threadId !== undefined) agent.threadId = threadId;
  return agent;
}

export async function boot(input: {
  mock?: MockA1;
  assets?: (config: BffConfig) => Record<string, BffAsset>;
  properties?: Record<string, unknown>;
  sessionToken?: string;
  core?: CopilotKitCore;
  /** Point the BFF at a real loopback Python backend instead of the mock. */
  backend?: { controlUrl: string; streamUrl: string; controlToken: string };
} = {}): Promise<Harness> {
  const mock = input.mock ?? new MockA1();
  if (input.mock === undefined) await mock.start();
  const config = makeConfig({
    controlUrl: input.backend?.controlUrl ?? mock.baseUrl(),
    streamUrl: input.backend?.streamUrl ?? mock.streamBaseUrl(),
    sessionToken: input.sessionToken,
  });
  if (input.backend !== undefined) config.controlToken = input.backend.controlToken;
  const assets = input.assets?.(config);
  const bff = await createBff({ config, assets });
  const core =
    input.core ??
    new CopilotKitCore({
      runtimeUrl: `${bff.url}/api/copilotkit`,
      // The pinned client is a browser class: in Node it does not add the
      // `Origin` header a browser sends on unsafe requests, so the harness
      // declares it explicitly. The CSRF gate is unchanged.
      headers: { "x-v29-session": config.sessionToken, origin: bff.url },
      properties: input.properties ?? {},
    });
  if (input.core === undefined) await waitConnected(core);
  const agent = agentOf(core);
  const close = async (): Promise<void> => {
    await bff.close();
    if (input.mock === undefined) await mock.stop();
  };
  return { mock, bff, core, agent, close };
}

/** The pre-start thread id the UI uses before a run is bound. */
export const TEST_CLIENT_SESSION_KEY = "test-client-session";
export const START_THREAD_ID = threadIdForStart(TEST_CLIENT_SESSION_KEY);

/** Run one start through the client agent; resolves when the stream settles. */
export async function runOnce(core: CopilotKitCore, agent: ClientAgent, text: string): Promise<void> {
  const message = { id: `user-${Math.random().toString(16).slice(2)}`, role: "user", content: text };
  let failure: string | null = null;
  const subscription = agent.subscribe({
    onRunErrorEvent: ({ event }: { event: { code?: string; message?: string } }) => {
      failure = `${event.code ?? "RUN_ERROR"}: ${event.message ?? ""}`;
    },
  });
  agent.threadId = START_THREAD_ID;
  agent.setMessages([message]);
  try {
    await core.runAgent({ agent: agent as never });
  } finally {
    subscription.unsubscribe();
  }
  if (failure !== null) throw new Error(`run failed: ${failure}`);
}

export function texts(agent: { messages: Array<{ id: string; content: string }> }): Array<[string, string]> {
  return agent.messages.map((message) => [message.id, message.content]);
}
