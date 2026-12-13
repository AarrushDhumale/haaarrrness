// ─────────────────────────────────────────────────────────────────────────────
// anthropic.ts — talk to the Claude Messages API with plain fetch.   [YOU: 3.3, optional]
//
// OPTIONAL (stage 3.3). Your main provider is OpenRouter (openrouter.ts). This
// adapter speaks Anthropic's NATIVE Messages format instead, which exposes
// Claude-specific features (signed thinking blocks, fine-grained cache
// breakpoints, eager tool-input streaming). Comparing the two formats is the
// lesson. You can use it two ways:
//   - via OpenRouter, which also serves this format: baseUrl "https://openrouter.ai/api"
//     and authToken = your OpenRouter key (→ POST https://openrouter.ai/api/v1/messages)
//   - directly against api.anthropic.com with an Anthropic API key.
//
// We use raw HTTP on purpose so you SEE the wire format. In a production tool
// you'd likely use the official SDK (@anthropic-ai/sdk), which does all of
// this for you. Once yours works, compare it with how pi-mono's `pi-ai`
// package and opencode handle the same stream.
//
// The flow:  ProviderRequest ──buildRequestBody──▶ JSON body ──fetch──▶ SSE
//            ──parseSSE──▶ SSEEvent ──eventsFromAnthropicStream──▶ StreamEvent
//
// READ: docs.claude.com/en/api/messages            (request body)
//       docs.claude.com/en/docs/build-with-claude/streaming   (event types — read it ALL)
//       docs.claude.com/en/docs/agents-and-tools/tool-use/overview
// LOOK: tests/fixtures/anthropic-*.sse — real-shaped streams. Read them before coding.
// ─────────────────────────────────────────────────────────────────────────────

import type { ContentBlock, Message, StopReason, Usage } from "../types.ts";
import type { Provider, ProviderRequest, StreamEvent, ToolSpec } from "./provider.ts";
import { parseSSE, type SSEEvent } from "./sse.ts";

export const ANTHROPIC_VERSION = "2023-06-01";

// ── 3.3a: request building ──────────────────────────────────────────────────

// TODO(3.3a): Convert our ToolSpecs to Anthropic tool definitions.
// HINT: Anthropic wants { name, description, input_schema } — note snake_case.
// HINT: Also set `eager_input_streaming: true` on each tool. It makes large tool
//       inputs (like a whole file for write_file) stream as they're generated
//       instead of arriving in one burst. The price: YOU must handle input JSON
//       that fails to parse (see 3.3b GOTCHA below).
export function toAnthropicTools(tools: ToolSpec[]): Record<string, unknown>[] {
  throw new Error("TODO(3.3a): toAnthropicTools");
}

// TODO(3.3a): Convert our internal Messages to Anthropic's `messages` array.
// HINT: Our format was designed to mirror Anthropic's, so this is mostly a copy.
//       Map each block by its `type` and build a fresh object.
// HINT: Only include optional fields (`signature`, `is_error`) when they're set —
//       don't send `is_error: undefined`.
// GOTCHA: thinking blocks MUST round-trip unchanged (same `thinking` text, same
//         `signature`). Dropping or editing them breaks the model's reasoning chain.
// GOTCHA: Send only { type, thinking, signature }: never our OpenRouter-only `details`.
//         Drop thinking blocks that have no signature (they came from another provider).
export function toAnthropicMessages(messages: Message[]): Record<string, unknown>[] {
  throw new Error("TODO(3.3a): toAnthropicMessages");
}

// TODO(3.3a): Build the JSON body for POST /v1/messages.
// HINT: Fields: model, max_tokens, stream: true, system (a string is fine for now),
//       messages, tools, thinking: { type: "adaptive" },
//       output_config: { effort } (only if req.effort is set).
// HINT: Omit `tools` entirely when there are none.
//
// TODO(3.3d): Prompt caching. Without it you re-pay for the whole history every
//            turn. With it, repeated prefixes cost ~10%.
// HINT: Send `system` as an array: [{ type: "text", text, cache_control: { type: "ephemeral" } }].
// HINT: Also put cache_control on the LAST content block of the LAST message.
//       The cache is a PREFIX match (tools → system → messages): marking the end
//       of history means next turn's request reuses everything up to here.
// GOTCHA: Don't mutate req.messages — copy the block you add cache_control to.
// READ: docs.claude.com/en/docs/build-with-claude/prompt-caching
// TEST: bun test -t "3.3d"
export function buildRequestBody(req: ProviderRequest): Record<string, unknown> {
  throw new Error("TODO(3.3a): buildRequestBody");
}

// ── 3.3b: response stream → our StreamEvents ────────────────────────────────

// TODO(3.3b): Turn Anthropic SSE events into our StreamEvents, and assemble the
//             final Message.
//
// The event sequence (see the fixtures!):
//   message_start          → message.usage has input_tokens (+ cache_* tokens)
//   content_block_start    → { index, content_block: {type: "text"|"thinking"|"tool_use", ...} }
//   content_block_delta    → { index, delta: {type: "text_delta", text}
//                                            | {type: "thinking_delta", thinking}
//                                            | {type: "signature_delta", signature}
//                                            | {type: "input_json_delta", partial_json} }
//   content_block_stop     → { index }  ← tool_use input JSON is complete now: parse it
//   message_delta          → { delta: { stop_reason }, usage: { output_tokens } }
//   message_stop           → done: yield message_done
//   ping                   → ignore
//   error                  → { error: { type, message } } → yield { type: "error" }
//
// HINT: Keep an array of in-progress blocks keyed by `index`. For tool_use
//       blocks also keep a string buffer of partial_json per index.
// HINT: Yield as you go: text_delta / thinking_delta / tool_call_start /
//       tool_call_delta. Yield message_done once, at message_stop.
// HINT: Map stop reasons: end_turn | tool_use | max_tokens | refusal pass
//       through; anything else (stop_sequence, pause_turn, …) → "end_turn".
// HINT: Usage (from message_start): cacheReadTokens ← cache_read_input_tokens,
//       cacheWriteTokens ← cache_creation_input_tokens (only when present).
//       inputTokens ← input_tokens + cache read + cache write: Anthropic's
//       input_tokens counts only the UNcached part, but our Usage means "all".
//       outputTokens ← message_delta usage.output_tokens (cumulative: take the latest).
// HINT: Skip block types you don't know (e.g. "redacted_thinking", server tools)
//       rather than crashing.
// GOTCHA: A tool with NO arguments streams an empty partial_json ("") — parse
//         "" as {}.
// GOTCHA: With eager_input_streaming the JSON can be invalid/truncated. Don't
//         throw: set input to { _parse_error: "<message>", _raw: "<the json>" }.
//         The loop (1.3) turns that into an error tool_result the model can fix.
// GOTCHA: `data` is a JSON string — JSON.parse it. Use `ev.event` or the parsed
//         `type` field, they match.
//
// TEST: bun test tests/anthropic.test.ts
export async function* eventsFromAnthropicStream(
  events: AsyncIterable<SSEEvent>,
): AsyncGenerator<StreamEvent> {
  throw new Error("TODO(3.3b): eventsFromAnthropicStream");
}

// ── 3.3c: the provider ──────────────────────────────────────────────────────

export interface AnthropicOptions {
  apiKey?: string;
  authToken?: string;
  baseUrl?: string;
  /** Injectable for tests. Defaults to global fetch. */
  fetch?: typeof fetch;
}

export class AnthropicProvider implements Provider {
  readonly name = "anthropic";
  constructor(private opts: AnthropicOptions) {}

  // TODO(3.3c): POST the body and stream events back.
  // HINT: URL: `${baseUrl ?? "https://api.anthropic.com"}/v1/messages`
  // HINT: Headers: "content-type": "application/json",
  //                "anthropic-version": ANTHROPIC_VERSION,
  //                and EITHER "x-api-key": apiKey  OR  "authorization": `Bearer ${authToken}`.
  // HINT: Pass `signal: req.signal` so Ctrl-C cancels the HTTP request too.
  // HINT: If !res.ok → yield { type: "error", error: `${res.status}: ${await res.text()}` } and return.
  //       (Read the error body — it tells you exactly which field was wrong.)
  // HINT: Otherwise: yield* eventsFromAnthropicStream(parseSSE(res.body!))
  // HINT: Wrap it in try/catch and yield an error event on network failure.
  //       If req.signal?.aborted, yield { type: "error", error: "aborted" }.
  // LATER: retry 429 / 529 with exponential backoff, honoring `retry-after`.
  async *stream(req: ProviderRequest): AsyncGenerator<StreamEvent> {
    throw new Error("TODO(3.3c): AnthropicProvider.stream");
  }
}
