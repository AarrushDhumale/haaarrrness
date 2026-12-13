// ─────────────────────────────────────────────────────────────────────────────
// config.ts — settings from env vars + defaults.               [GIVEN, complete]
// Bun loads .env automatically, so process.env already has your keys.
// ─────────────────────────────────────────────────────────────────────────────

import { join } from "node:path";
import { homedir } from "node:os";
import { OPENROUTER_BASE_URL } from "./providers/openrouter.ts";

export interface Config {
  /** OpenRouter API key (openrouter.ai/keys). Sent as `Authorization: Bearer …`. */
  apiKey?: string;
  /** OpenRouter by default; any OpenAI-compatible server works (e.g. Ollama's http://localhost:11434/v1). */
  baseUrl: string;
  /** OpenRouter model slug, "vendor/model", e.g. "anthropic/claude-sonnet-5.5". */
  model: string;
  /** Reasoning effort (3.2). Unset = don't ask for reasoning. */
  effort?: string;
  /**
   * Output cap per request. Keep it modest on OpenRouter: it checks you can
   * afford max_tokens up front, so a huge value can 402 on a small balance.
   */
  maxTokens: number;
  /** Used by compaction to decide when history is "too big". */
  contextWindow: number;
  /** Where JSONL sessions are stored. */
  sessionDir: string;
  /** Shown on openrouter.ai's activity page / app rankings. */
  appName?: string;
  appUrl?: string;
  /** Stage 3.3 (optional): the native Anthropic Messages adapter. */
  anthropic: { apiKey?: string; authToken?: string; baseUrl: string };
}

export function loadConfig(env: Record<string, string | undefined> = process.env): Config {
  return {
    apiKey: env.OPENROUTER_API_KEY || undefined,
    baseUrl: env.OPENROUTER_BASE_URL || OPENROUTER_BASE_URL,
    model: env.HAAARRR_MODEL || "anthropic/claude-sonnet-5.5",
    effort: env.HAAARRR_EFFORT || undefined,
    maxTokens: Number(env.HAAARRR_MAX_TOKENS || 16000),
    contextWindow: Number(env.HAAARRR_CONTEXT_WINDOW || 200_000),
    sessionDir: env.HAAARRR_SESSION_DIR || join(homedir(), ".haaarrr", "sessions"),
    appName: env.HAAARRR_APP_NAME ?? "haaarrr",
    appUrl: env.HAAARRR_APP_URL || undefined,
    anthropic: {
      apiKey: env.ANTHROPIC_API_KEY || undefined,
      authToken: env.ANTHROPIC_AUTH_TOKEN || undefined,
      baseUrl: env.ANTHROPIC_BASE_URL || "https://api.anthropic.com",
    },
  };
}
