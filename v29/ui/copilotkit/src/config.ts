/**
 * BFF process configuration.
 *
 * Everything identity-bearing is server-side: the browser never learns the
 * control-plane token, the principal, the upstream URL or any provider material.
 */

export type BffConfig = {
  /** Loopback bind; the BFF refuses any other host. */
  host: "127.0.0.1";
  port: number;
  controlUrl: string;
  /** A1-read may live on its own loopback port; defaults to `controlUrl`. */
  streamUrl: string;
  controlToken: string;
  principal: string;
  /** Opaque browser session token; random per process unless pinned. */
  sessionToken: string;
  /** Path to a built UI bundle directory (index.html + client.js). */
  uiDir: string | null;
  title: string;
};

function required(env: NodeJS.ProcessEnv, key: string): string {
  const value = env[key];
  if (typeof value !== "string" || value.length === 0) throw new Error(`missing env ${key}`);
  return value;
}

function readPort(value: string | undefined, fallback: number): number {
  if (value === undefined || value === "") return fallback;
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < 0 || parsed > 65535) throw new Error("invalid port");
  return parsed;
}

export function loadConfig(env: NodeJS.ProcessEnv = process.env): BffConfig {
  const controlUrl = env.V29_CONTROL_URL ?? "http://127.0.0.1:4318";
  const parsed = new URL(controlUrl);
  if (parsed.protocol !== "http:" || !["127.0.0.1", "localhost", "[::1]"].includes(parsed.hostname)) {
    throw new Error("V29_CONTROL_URL must be loopback http");
  }
  const rawStream = env.V29_STREAM_URL;
  const streamUrl = rawStream === undefined || rawStream === "" ? controlUrl : rawStream;
  const parsedStream = new URL(streamUrl);
  if (parsedStream.protocol !== "http:" || !["127.0.0.1", "localhost", "[::1]"].includes(parsedStream.hostname)) {
    throw new Error("V29_STREAM_URL must be loopback http");
  }
  return {
    host: "127.0.0.1",
    port: readPort(env.V29_BFF_PORT, 4319),
    controlUrl: parsed.toString().replace(/\/$/, ""),
    streamUrl: parsedStream.toString().replace(/\/$/, ""),
    controlToken: required(env, "V29_CONTROL_TOKEN"),
    principal: env.V29_PRINCIPAL ?? "local-owner",
    sessionToken: env.V29_UI_SESSION_TOKEN ?? randomToken(),
    uiDir: env.V29_UI_DIR ?? null,
    title: env.V29_UI_TITLE ?? "V29 Agent",
  };
}

function randomToken(): string {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  return Buffer.from(bytes).toString("base64url");
}
