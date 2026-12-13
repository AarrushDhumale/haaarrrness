// ─────────────────────────────────────────────────────────────────────────────
// provider.ts — the contract every model provider implements.   [GIVEN, complete]
//
// A provider turns (system prompt + history + tools) into a STREAM of events.
// Streaming matters: users want to see text as it's generated, and long
// responses can hit HTTP timeouts if you wait for the whole thing.
//
// The final event of every successful stream is `message_done`, which carries
// the fully-assembled assistant Message. The loop only needs that one; the
// deltas are for the UI.
// ─────────────────────────────────────────────────────────────────────────────

import type { JSONSchema, Message, StopReason, Usage } from "../types.ts";

/** What the model sees about a tool: name, description, input schema. */
export interface ToolSpec {
  name: string;
  description: string;
  inputSchema: JSONSchema;
}

export interface ProviderRequest {
  model: string;
  system: string;
  messages: Message[];
  tools: ToolSpec[];
  maxTokens: number;
  /** Reasoning effort hint ("low" | "medium" | "high" | "xhigh" | "max"). Providers may ignore it. */
  effort?: string;
  signal?: AbortSignal;
}

export type StreamEvent =
  | { type: "text_delta"; text: string }
  | { type: "thinking_delta"; text: string }
  | { type: "tool_call_start"; id: string; name: string }
  | { type: "tool_call_delta"; id: string; partialJson: string }
  | { type: "message_done"; message: Message; stopReason: StopReason; usage: Usage }
  | { type: "error"; error: string };

export interface Provider {
  readonly name: string;
  stream(req: ProviderRequest): AsyncIterable<StreamEvent>;
}

/**
 * Convenience: drain a stream and return the final message. Useful for
 * non-interactive calls such as compaction summaries. [GIVEN]
 */
export async function complete(
  provider: Provider,
  req: ProviderRequest,
): Promise<Extract<StreamEvent, { type: "message_done" }>> {
  for await (const ev of provider.stream(req)) {
    if (ev.type === "error") throw new Error(ev.error);
    if (ev.type === "message_done") return ev;
  }
  throw new Error("Provider stream ended without message_done");
}
