// ─────────────────────────────────────────────────────────────────────────────
// repl.ts — a plain readline chat UI.                             [YOU: 1.6, 2.4e]
//
// Start ugly and working; make it pretty in stage 5 (Ink / pi-tui / opentui).
// The UI is just a consumer of loop callbacks: keep ALL agent logic out of here,
// and swapping the UI later (TUI, web, Slack bot like OpenClaw) is easy.
// ─────────────────────────────────────────────────────────────────────────────

import * as readline from "node:readline/promises";
import { stdin, stdout } from "node:process";
import type { Message, ToolResultBlock, ToolUseBlock } from "../types.ts";
import { runTurn, type AgentOptions } from "../agent/loop.ts";
import type { PromptAnswer } from "../permissions.ts";
import type { StreamEvent } from "../providers/provider.ts";

/** ANSI colors. [GIVEN] */
export const c = {
  dim: (s: string) => `\x1b[2m${s}\x1b[0m`,
  bold: (s: string) => `\x1b[1m${s}\x1b[0m`,
  red: (s: string) => `\x1b[31m${s}\x1b[0m`,
  green: (s: string) => `\x1b[32m${s}\x1b[0m`,
  yellow: (s: string) => `\x1b[33m${s}\x1b[0m`,
  cyan: (s: string) => `\x1b[36m${s}\x1b[0m`,
};

/** One-line preview of a tool call, e.g. `bash(npm test)`. [GIVEN] */
export function formatToolCall(call: ToolUseBlock): string {
  const arg = (call.input.command ?? call.input.path ?? call.input.pattern ?? "") as string;
  const short = String(arg).split("\n")[0]!.slice(0, 80);
  return `${c.cyan(call.name)}(${short})`;
}

export interface ReplOptions {
  /** Everything runTurn needs except `signal` and `callbacks` — the REPL provides those. */
  agent: Omit<AgentOptions, "signal" | "callbacks">;
  history: Message[];
  /** Called for every new message, e.g. to persist it (4.1). */
  onMessage?: (m: Message) => void | Promise<void>;
  /** Slash command `/compact` (4.2) — optional until you build it. */
  onCompact?: (history: Message[]) => Promise<Message[] | null>;
}

let rl: readline.Interface | undefined;
function getRl(): readline.Interface {
  rl ??= readline.createInterface({ input: stdin, output: stdout });
  return rl;
}

// TODO(2.4e): Ask the user whether a tool call may run.
// HINT: Print formatToolCall(call) and, for edit/write, the path. Then
//       answer = await getRl().question("Allow? [y]es / [a]lways / [n]o ")
//       "y" → "once", "a" → "always", anything else → "deny".
export async function askPermission(call: ToolUseBlock): Promise<PromptAnswer> {
  throw new Error("TODO(2.4e): askPermission");
}

// TODO(1.6): The REPL.
// HINT: Loop:
//   input = await getRl().question(c.bold("> "))
//   "" → continue;  "/exit" or "/quit" → break;  "/clear" → history.length = 0
//   "/compact" → opts.onCompact (stage 4)
//   otherwise:
//     const controller = new AbortController()
//     Ctrl-C: getRl().on("SIGINT", …) → controller.abort() while a turn runs (2.5)
//     const result = await runTurn(opts.history, input, { ...opts.agent, signal: controller.signal,
//        callbacks: { onEvent, onToolStart, onToolEnd, onMessage: opts.onMessage } })
//     print a dim footer: stopReason (if not end_turn) + token usage + cost,
//       e.g. "1.2k in (1.0k cached) · 30 out · $0.0041"  (usage.costUsd comes from OpenRouter)
//
// HINT: Rendering, in the callbacks:
//   onEvent text_delta      → stdout.write(ev.text)   (no newline: it's streaming!)
//   onEvent error           → print in red
//   onToolStart             → "\n⏺ " + formatToolCall(call)
//   onToolEnd               → first ~3 lines of result.content, dimmed (red if is_error)
// HINT: Wrap runTurn in try/catch: an exception should print, not kill the REPL.
// GOTCHA: readline's own SIGINT handler closes the prompt. Register yours on the
//         rl instance and decide: abort the turn if one is running, else exit.
export async function startRepl(opts: ReplOptions): Promise<void> {
  throw new Error("TODO(1.6): startRepl");
}

