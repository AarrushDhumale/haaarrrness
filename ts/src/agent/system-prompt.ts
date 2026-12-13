// ─────────────────────────────────────────────────────────────────────────────
// system-prompt.ts — what the model is told before anything else.   [YOU: 1.4, 4.3]
//
// Mario Zechner's pi ships a system prompt of under 1000 tokens and does
// fine. Modern models need far less hand-holding than 2024-era prompts
// assumed. Start small, add a rule only when you SEE a failure it fixes.
//
// READ: mariozechner.at — "What I learned building an opinionated and minimal coding agent"
//       anthropic.com/engineering/effective-context-engineering-for-ai-agents
// COMPARE: the prompts in opencode (packages/opencode/src/session/prompt/*.txt),
//          and codex (codex-rs/core/prompt.md)
// ─────────────────────────────────────────────────────────────────────────────

import { existsSync } from "node:fs";
import { dirname, join } from "node:path";

// TODO(1.4a): Make this yours. This is a deliberately bare starting point.
// HINT: Things worth saying: what the agent is, that it works in a real repo
//       through tools, to read code before editing it, to verify work (run
//       tests/the program), and to keep final answers short.
// HINT: Things NOT worth saying: "You are a world-class expert…", walls of
//       ALL-CAPS rules, tool docs (those belong in each tool's description).
export const BASE_PROMPT = `You are haaarrr, a coding agent running in the user's terminal.
You help with software tasks by using the tools available to you.
`;

export interface PromptEnv {
  cwd: string;
  platform: string;
  /** e.g. "2026-12-09". Pass it in so tests are deterministic. */
  date: string;
  toolNames: string[];
  /** Contents of AGENTS.md etc., from loadProjectInstructions (4.3). */
  projectInstructions?: string;
}

// TODO(1.4b): Assemble the system prompt.
// HINT: BASE_PROMPT, then an <env> section with cwd, platform, date and the
//       tool names, then — only if present — the project instructions wrapped
//       in <project_instructions>…</project_instructions>.
// HINT: XML-ish tags are a cheap, reliable way to delimit sections for Claude.
// GOTCHA: Prompt caching is a prefix match. Anything that changes per request
//         (a timestamp with seconds, a random id) here invalidates the cache
//         for EVERYTHING after it. A date is fine; Date.now() is not.
// TEST: bun test -t "1.4"
export function buildSystemPrompt(env: PromptEnv): string {
  throw new Error("TODO(1.4b): buildSystemPrompt");
}

export const INSTRUCTION_FILES = ["AGENTS.md", "CLAUDE.md"];

// TODO(4.3): Find project instructions (the AGENTS.md convention, agents.md).
// HINT: Walk from `cwd` UP through parent directories until `stopAt` (default:
//       filesystem root). In each dir, check INSTRUCTION_FILES in order.
// HINT: Collect every file found; return them ordered from OUTERMOST to
//       innermost dir (more specific instructions come last and win), each
//       prefixed with a header like "# From <path>". Join with "\n\n".
// HINT: Return undefined if nothing was found.
// HINT: Use existsSync + Bun.file(path).text(); dirname(dir) === dir means you hit the root.
// TEST: bun test -t "4.3"
export async function loadProjectInstructions(
  cwd: string,
  stopAt?: string,
): Promise<string | undefined> {
  throw new Error("TODO(4.3): loadProjectInstructions");
}
