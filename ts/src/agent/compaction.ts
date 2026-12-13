// ─────────────────────────────────────────────────────────────────────────────
// compaction.ts — keep long sessions inside the context window.     [YOU: 4.2]
//
// Every turn re-sends the whole history. Eventually it won't fit (or it gets
// slow/expensive, and models get worse at using very long context). Fixes:
//   1. Truncate big old tool outputs (cheap, lossy).
//   2. Summarize old turns into one message, keep recent turns verbatim.
//
// READ: anthropic.com/engineering/effective-context-engineering-for-ai-agents
//       ("Compaction" section)
// COMPARE: opencode packages/opencode/src/session/compaction.ts
//          pi-mono packages/coding-agent (search "compact")
// ALSO SEE: the Claude API has SERVER-SIDE compaction (beta) — once yours works,
//           read about it and compare trade-offs.
// ─────────────────────────────────────────────────────────────────────────────

import type { Message } from "../types.ts";
import { complete, type Provider, type ToolSpec } from "../providers/provider.ts";
import { truncateMiddle } from "../tools/truncate.ts";

// TODO(4.2a): A rough token estimate: total characters / 4, rounded UP.
// HINT: Count text, thinking text, tool_result content, and for tool_use:
//       name + JSON.stringify(input).
// HINT: It's an estimate on purpose. For exact numbers the API has a
//       count_tokens endpoint, and every response reports real usage.
export function estimateTokens(messages: Message[]): number {
  throw new Error("TODO(4.2a): estimateTokens");
}

export function shouldCompact(messages: Message[], contextWindow: number, threshold = 0.75): boolean {
  return estimateTokens(messages) >= contextWindow * threshold;
}

// TODO(4.2b): Return a NEW array where every tool_result longer than maxChars is
//             shortened with truncateMiddle (tools/truncate.ts).
// HINT: Leave the LAST message alone — the model hasn't seen those results yet.
// GOTCHA: Don't mutate the input messages. Copy what you change.
export function truncateToolResults(messages: Message[], maxChars: number): Message[] {
  throw new Error("TODO(4.2b): truncateToolResults");
}

// TODO(4.2c): Split history into `old` (to summarize) and `recent` (kept verbatim).
// HINT: Start at index max(0, length - keepRecent) and walk BACKWARD until you
//       find a "real" user message: role "user" with NO tool_result blocks.
//       That's where `recent` starts.
// HINT: If you reach index 0 without finding one, there's nothing to compact:
//       return { old: [], recent: messages }.
// GOTCHA: Why the walk? If `recent` started with a tool_result, its tool_use
//         would be in `old` (summarized away) and the API would reject the history.
export function splitForCompaction(
  messages: Message[],
  keepRecent: number,
): { old: Message[]; recent: Message[] } {
  throw new Error("TODO(4.2c): splitForCompaction");
}

export const COMPACTION_REQUEST = `Summarize the conversation so far so that work can continue from your summary alone.
Include: the user's goals, decisions made, files read/changed (with paths), commands run and their results,
errors hit and how they were fixed, and what remains to be done. Be specific and concise.`;

export interface CompactOptions {
  provider: Provider;
  model: string;
  tools: ToolSpec[];
  keepRecent?: number;
  maxTokens?: number;
}

// TODO(4.2d): Summarize `old`, return the new, shorter history.
// HINT: const { old, recent } = splitForCompaction(messages, keepRecent ?? 6)
//       If old is empty → return null (nothing to do).
// HINT: Ask the model: complete(provider, { model, system: "You summarize coding sessions.",
//       messages: [...old, userText(COMPACTION_REQUEST)], tools, maxTokens })
//       and take textOf(result.message) as the summary.
// HINT: Pass the same `tools`: the old messages contain tool_use blocks, and the
//       model should see the same tool definitions it saw when making them.
// HINT: New history = recent, but with the summary PREPENDED to recent[0]'s
//       content as a text block: "<summary>\n…\n</summary>". (Merging avoids two
//       user messages in a row.)
// GOTCHA: Strip `thinking` blocks from the kept messages: they were produced in a
//         context that no longer exists, and newer models validate that.
// TEST: bun test tests/compaction.test.ts
export async function compact(
  messages: Message[],
  opts: CompactOptions,
): Promise<{ summary: string; messages: Message[] } | null> {
  throw new Error("TODO(4.2d): compact");
}

