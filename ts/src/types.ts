// ─────────────────────────────────────────────────────────────────────────────
// types.ts — the harness's INTERNAL message format.            [GIVEN, complete]
//
// Every provider adapter translates to/from these types, so the rest of the
// harness (loop, tools, sessions, UI) never sees a provider-specific shape.
// It deliberately mirrors the Anthropic Messages API content-block model,
// because that model (a message = a list of typed blocks) generalises well.
// ─────────────────────────────────────────────────────────────────────────────

export type Role = "user" | "assistant";

export interface TextBlock {
  type: "text";
  text: string;
}

/**
 * Model reasoning. On current Claude models the text is often empty (display
 * "omitted"), but the block MUST still be sent back unchanged on the next
 * request, signature included, or the model loses its reasoning context.
 */
export interface ThinkingBlock {
  type: "thinking";
  thinking: string;
  /** Anthropic's native format: proof the reasoning is genuine. */
  signature?: string;
  /** OpenRouter's format: the raw `reasoning_details` array, sent back as-is (3.2). */
  details?: unknown[];
}

/** The model asking us to run a tool. `id` links it to the matching result. */
export interface ToolUseBlock {
  type: "tool_use";
  id: string;
  name: string;
  input: Record<string, unknown>;
}

/** Our answer to a ToolUseBlock. Always sent inside a `user` message. */
export interface ToolResultBlock {
  type: "tool_result";
  tool_use_id: string;
  content: string;
  is_error?: boolean;
}

export type ContentBlock = TextBlock | ThinkingBlock | ToolUseBlock | ToolResultBlock;

export interface Message {
  role: Role;
  content: ContentBlock[];
}

export interface Usage {
  /** ALL prompt tokens for the request, cached ones included. */
  inputTokens: number;
  outputTokens: number;
  /** Of inputTokens, how many were read from the prompt cache (cheap). */
  cacheReadTokens?: number;
  /** Of inputTokens, how many were written to the prompt cache (a bit pricier). */
  cacheWriteTokens?: number;
  /** What the request cost, in USD (OpenRouter reports this). */
  costUsd?: number;
}

/**
 * Why the model (or our loop) stopped.
 * - end_turn:   model finished talking
 * - tool_use:   model wants tool results before continuing
 * - max_tokens: hit the output cap mid-answer
 * - refusal:    safety classifier declined (check before reading content!)
 * - aborted:    the user pressed Ctrl-C / signal fired
 * - max_iterations: our loop's safety cap tripped
 * - error:      transport / API error
 */
export type StopReason =
  | "end_turn"
  | "tool_use"
  | "max_tokens"
  | "refusal"
  | "aborted"
  | "max_iterations"
  | "error";

/** A JSON Schema object describing a tool's input. Kept loose on purpose. */
export interface JSONSchema {
  type: "object";
  properties: Record<string, unknown>;
  required?: string[];
  additionalProperties?: boolean;
  [key: string]: unknown;
}

// Small helpers that are handy everywhere. Given, use them freely.
export const text = (t: string): TextBlock => ({ type: "text", text: t });
export const userText = (t: string): Message => ({ role: "user", content: [text(t)] });
export const toolUses = (m: Message): ToolUseBlock[] =>
  m.content.filter((b): b is ToolUseBlock => b.type === "tool_use");
export const textOf = (m: Message): string =>
  m.content
    .filter((b): b is TextBlock => b.type === "text")
    .map((b) => b.text)
    .join("");
