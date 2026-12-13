// ─────────────────────────────────────────────────────────────────────────────
// loop.ts — THE agent loop. The heart of every harness.        [YOU: 1.3, 2.5]
//
//   user msg ─▶ model ─▶ assistant msg ─┬─ no tool calls ─▶ done
//                 ▲                     │
//                 └── tool_result msg ◀─┴─ tool calls ─▶ run tools
//
// It really is just a while loop. Everything else in a harness (permissions,
// compaction, sub-agents, UI) hangs off this function.
//
// READ: ampcode.com/how-to-build-an-agent          (the whole thing, ~20 min)
//       github.com/SWE-agent/mini-swe-agent         (agents/default.py — ~100 lines)
// COMPARE (after yours works):
//       pi-mono/packages/agent/src/agent-loop.ts
//       opencode/packages/opencode/src/session/  (search for the processor / loop)
// ─────────────────────────────────────────────────────────────────────────────

import type { Message, StopReason, ToolResultBlock, ToolUseBlock, Usage } from "../types.ts";
import type { Provider, StreamEvent } from "../providers/provider.ts";
import type { ToolContext, ToolRegistry } from "../tools/tool.ts";

/** Anything that can approve/deny a tool call. See permissions.ts (2.4). */
export interface PermissionGate {
  check(call: ToolUseBlock): Promise<boolean>;
}

export interface LoopCallbacks {
  /** Every streamed event, for the UI to render text as it arrives. */
  onEvent?(ev: StreamEvent): void;
  onToolStart?(call: ToolUseBlock): void;
  onToolEnd?(call: ToolUseBlock, result: ToolResultBlock): void;
  /** Called for EVERY message appended to history (user, assistant, tool results).
   *  The session store (4.1) hooks in here to persist the conversation. */
  onMessage?(message: Message): void | Promise<void>;
}

export interface AgentOptions {
  provider: Provider;
  model: string;
  system: string;
  tools: ToolRegistry;
  ctx: ToolContext;
  maxTokens?: number;
  effort?: string;
  /** Safety cap on model calls per turn. Default 50. */
  maxIterations?: number;
  permissions?: PermissionGate;
  signal?: AbortSignal;
  callbacks?: LoopCallbacks;
}

export interface TurnResult {
  stopReason: StopReason;
  usage: Usage;
  /** Number of model calls made this turn. */
  iterations: number;
  error?: string;
}

// TODO(1.3a): Execute ONE tool call and ALWAYS return a ToolResultBlock.
//
// The golden rule: never throw out of here. Every failure becomes a
// tool_result with is_error: true, because the model can read the error
// message and fix its mistake on the next step. That self-correction is
// most of what makes agents work.
//
// HINT: Order of checks:
//   1. tool not in registry   → error "Unknown tool: X. Available tools: a, b, c"
//   2. "_parse_error" in input → error "Invalid JSON in tool input: ..." (from 1.2c)
//   3. a `required` schema field missing from input → error naming the field
//   4. opts.permissions?.check(call) is false → error "Permission denied by user."
//   5. try { content = await tool.execute(call.input, opts.ctx) }
//      catch (e) { error with e.message }
// HINT: tool_use_id must equal call.id — that's how the model matches results to calls.
// TEST: bun test -t "1.3a"
export async function executeToolCall(
  call: ToolUseBlock,
  opts: AgentOptions,
): Promise<ToolResultBlock> {
  throw new Error("TODO(1.3a): executeToolCall");
}

// TODO(1.3b): Run one user turn to completion. MUTATES `history` (appends to it).
//
// HINT: Pseudocode:
//   push user message (string → userText(), see types.ts); notify onMessage
//   for i in 1..maxIterations:
//     if aborted → return "aborted"
//     stream provider.stream({ model, system, messages: history, tools: tools.specs(),
//                              maxTokens, effort, signal })
//       forward every event to callbacks.onEvent
//       on "error"        → return { stopReason: signal aborted ? "aborted" : "error", error }
//       on "message_done" → keep message, stopReason, add usage to the running total
//                              (tokens, and costUsd when the provider reports it)
//     push the assistant message; notify onMessage
//     calls = toolUses(message)
//     if no calls → return { stopReason: <the model's stop reason>, ... }
//     results = for each call: onToolStart → executeToolCall → onToolEnd
//     push ONE user message containing ALL results; notify onMessage
//   return "max_iterations"
//
// HINT: Await onMessage (it may write to disk).
// GOTCHA: ALL tool_results for one assistant message go in ONE user message,
//         in the same order as the calls. Splitting them up confuses the model
//         and teaches it to stop making parallel calls.
// GOTCHA: The API REJECTS a history where an assistant tool_use has no matching
//         tool_result. So when aborted while tools are pending (2.5), you must
//         still push results — e.g. is_error "Interrupted by user." — for every
//         call that didn't run, before returning "aborted".
// GOTCHA: stopReason "refusal" or "max_tokens" with tool calls present: don't
//         run the tools (input may be truncated). Return that stopReason.
//
// TODO(2.5): Interrupts. The UI creates an AbortController per turn and passes
//            its signal. Check `signal.aborted` before each model call and before
//            each tool call. (Tools also get it via ctx.signal — bash should kill
//            its child process.)
//
// LATER (2.x): run read-only tools concurrently with Promise.all; keep writers sequential.
// TEST: bun test tests/loop.test.ts
export async function runTurn(
  history: Message[],
  input: string | Message,
  opts: AgentOptions,
): Promise<TurnResult> {
  throw new Error("TODO(1.3b): runTurn");
}
