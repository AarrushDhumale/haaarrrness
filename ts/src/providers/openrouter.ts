// ─────────────────────────────────────────────────────────────────────────────
// openrouter.ts — talk to OpenRouter with plain fetch.          [YOU: 1.2, 3.1, 3.2]
//
// OpenRouter is one API key for hundreds of models (Claude, GPT, Gemini, Llama,
// DeepSeek, free ones...). It speaks the OpenAI **Chat Completions** format, the
// lingua franca of LLM APIs, so this same adapter also works with OpenAI,
// Groq, vLLM, LM Studio and Ollama (http://localhost:11434/v1): just change
// `baseUrl`.
//
// We use raw HTTP on purpose so you SEE the wire format. Once yours works,
// compare it with how pi-mono's `packages/ai` and opencode handle it.
//
// The flow:  ProviderRequest ──buildRequestBody──▶ JSON body ──fetch──▶ SSE
//            ──parseSSE──▶ SSEEvent ──eventsFromOpenAIStream──▶ StreamEvent
//
// The interesting part is the IMPEDANCE MISMATCH with our internal format
// (src/types.ts), which uses typed content blocks:
//   ours:   system prompt is separate
//   theirs: system is messages[0] with role "system"
//   ours:   assistant content blocks incl. tool_use { id, name, input: object }
//   theirs: assistant { content: string|null, tool_calls: [{ id, type: "function",
//                        function: { name, arguments: "<JSON STRING>" } }] }
//   ours:   ONE user message holding [tool_result, tool_result]
//   theirs: one { role: "tool", tool_call_id, content } message PER result
//
// READ: openrouter.ai/docs/api/reference/overview        (request/response shapes)
//       openrouter.ai/docs/api/reference/streaming       (SSE, comments, errors)
//       openrouter.ai/docs/guides/features/tool-calling
//       platform.openai.com/docs/guides/function-calling (the streaming section)
// LOOK: tests/fixtures/openrouter-*.sse: real-shaped streams. Read them before coding.
// ─────────────────────────────────────────────────────────────────────────────

import type { ContentBlock, Message, StopReason, Usage } from "../types.ts";
import type { Provider, ProviderRequest, StreamEvent, ToolSpec } from "./provider.ts";
import { parseSSE, type SSEEvent } from "./sse.ts";

export const OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1";

// ── 1.2b: request building ──────────────────────────────────────────────────

// TODO(1.2b): Convert our ToolSpecs to Chat Completions tool definitions:
//   { type: "function", function: { name, description, parameters: <inputSchema> } }
export function toOpenAITools(tools: ToolSpec[]): Record<string, unknown>[] {
  throw new Error("TODO(1.2b): toOpenAITools");
}

// TODO(1.2b): Convert system + our messages to the Chat Completions `messages` array.
// HINT: Start with { role: "system", content: system }.
// HINT: user message → FIRST one { role: "tool", tool_call_id, content } per
//       tool_result block, THEN (only if there's any text) one
//       { role: "user", content: <all text blocks joined with "\n"> }.
//       (Tool results must come right after the assistant message that asked for them.)
// HINT: assistant message → { role: "assistant", content: <joined text, or null if none> }
//       plus `tool_calls` (ONLY if there are tool_use blocks), with
//       arguments: JSON.stringify(input).
// HINT: thinking blocks: skip them for now. In 3.2 you'll send their `details`
//       back as `reasoning_details` on the assistant message.
// GOTCHA: is_error has no equivalent here. Just send the content (our tools
//         already write "Error: ..." into it).
export function toOpenAIMessages(system: string, messages: Message[]): Record<string, unknown>[] {
  throw new Error("TODO(1.2b): toOpenAIMessages");
}

// TODO(1.2b): Build the JSON body for POST /chat/completions.
// HINT: { model, messages, max_tokens, stream: true } plus `tools` (omit the key
//       entirely when there are no tools).
// HINT: You do NOT need `stream_options` or `usage: { include: true }`: OpenRouter
//       always sends usage in the last chunk (those params are deprecated there).
//
// TODO(3.1): Prompt caching. Without it you re-pay full price for the whole
//            history every turn; cached prefixes cost ~10%.
// HINT: OpenAI, DeepSeek, Gemini etc. cache automatically. Anthropic models need
//       opting in: when req.model starts with "anthropic/", add the top-level
//       field  cache_control: { type: "ephemeral" }.  OpenRouter then caches up
//       to the end of the conversation for you.
// HINT: Check it worked: the 2nd turn's usage should show cacheReadTokens > 0
//       (the prompt must be > ~512–4096 tokens depending on the model).
// READ: openrouter.ai/docs/guides/best-practices/prompt-caching
// TEST: bun test -t "3.1"
//
// TODO(3.2): Reasoning. If req.effort is set, add  reasoning: { effort: req.effort }.
// TEST: bun test -t "3.2"
export function buildRequestBody(req: ProviderRequest): Record<string, unknown> {
  throw new Error("TODO(1.2b): buildRequestBody");
}

// ── 1.2c: response stream → our StreamEvents ────────────────────────────────

// TODO(1.2c): Turn the chunk stream into our StreamEvents, and assemble the
//             final Message.
//
// Each SSE `data` is a JSON "chunk", except the final literal `[DONE]`:
//   { id, model, provider, choices: [{ index: 0, delta: {...}, finish_reason }], usage? }
//
//   choices[0].delta.content            → string: yield text_delta (skip "")
//   choices[0].delta.tool_calls[]       → each item has an `index`. The FIRST chunk
//        for an index carries `id` and `function.name` (yield tool_call_start);
//        every chunk may carry a `function.arguments` FRAGMENT (yield
//        tool_call_delta with it, and append it to that index's buffer).
//   choices[0].finish_reason            → "stop"→end_turn, "tool_calls"→tool_use,
//        "length"→max_tokens, "content_filter"→refusal, anything else→end_turn
//   usage (in the LAST chunk)           → see below
//   error (top-level, mid-stream)       → yield { type: "error", error: <message> }
//        and STOP: no message_done. (HTTP status was already 200, so errors that
//        happen during generation arrive like this.)
//
// HINT: Usage: inputTokens ← prompt_tokens, outputTokens ← completion_tokens,
//       cacheReadTokens ← prompt_tokens_details.cached_tokens,
//       cacheWriteTokens ← prompt_tokens_details.cache_write_tokens,
//       costUsd ← usage.cost. Only set the optional ones when present.
// HINT: Yield message_done ONCE, when you see `[DONE]` (or the stream ends without it).
//       Content order: one text block (if there was any text), then the tool_use
//       blocks in index order.
// GOTCHA: The last chunk repeats finish_reason AND carries usage. Don't emit twice.
// GOTCHA: Some chunks have `choices: []`. Use optional chaining everywhere.
// GOTCHA: A tool with no arguments may stream "" (parse as {}). Unparseable
//         JSON must NOT throw: set input to { _parse_error: "<message>", _raw: "<json>" }.
//         The loop (1.3) turns that into an error tool_result the model can fix.
// GOTCHA: OpenRouter sends keep-alive comments (": OPENROUTER PROCESSING").
//         Your parseSSE (1.2a) already drops comments, so you never see them here.
//
// TODO(3.2): Reasoning. Chunks may also carry
//   delta.reasoning            → a string of reasoning text
//   delta.reasoning_details[]  → objects like { type: "reasoning.text", text, signature?, index }
//                                or { type: "reasoning.summary", summary } or
//                                { type: "reasoning.encrypted", data }
// HINT: Collect every reasoning_details item, in order, into one array.
// HINT: Display: for each chunk, yield thinking_delta with delta.reasoning if it's
//       a non-empty string; otherwise with the text/summary of its reasoning_details.
// HINT: Put a thinking block FIRST in the final message:
//       { type: "thinking", thinking: <all displayed text>, details: <the array> }
//       (only if there was any reasoning). Then in toOpenAIMessages, send
//       `reasoning_details: block.details` on the assistant message, unchanged.
// WHY: For tool use, the model needs its own reasoning back, untouched, on the
//      next request. Drop it and Claude models lose their train of thought.
// VERIFY: OpenRouter's docs only say the array is "built by concatenating all
//      chunks in order". Print a raw stream once (with effort set) to see exactly
//      what fragments look like for your model.
// READ: openrouter.ai/docs/guides/best-practices/reasoning-tokens
//
// TEST: bun test tests/openrouter.test.ts
export async function* eventsFromOpenAIStream(
  events: AsyncIterable<SSEEvent>,
): AsyncGenerator<StreamEvent> {
  throw new Error("TODO(1.2c): eventsFromOpenAIStream");
}

// ── 1.2d: the provider ──────────────────────────────────────────────────────

export interface OpenRouterOptions {
  apiKey?: string;
  /** Defaults to OPENROUTER_BASE_URL. Point it at e.g. http://localhost:11434/v1 for Ollama. */
  baseUrl?: string;
  /** Optional app attribution, shown on openrouter.ai: sent as X-OpenRouter-Title / HTTP-Referer. */
  appName?: string;
  appUrl?: string;
  /** Injectable for tests. Defaults to global fetch. */
  fetch?: typeof fetch;
}

export class OpenRouterProvider implements Provider {
  readonly name = "openrouter";
  constructor(private opts: OpenRouterOptions) {}

  // TODO(1.2d): POST the body and stream events back.
  // HINT: URL: `${baseUrl ?? OPENROUTER_BASE_URL}/chat/completions`
  // HINT: Headers: "content-type": "application/json",
  //                "authorization": `Bearer ${apiKey}` (skip if no key: Ollama doesn't need one),
  //                "X-OpenRouter-Title": appName, "HTTP-Referer": appUrl (each only if set).
  // HINT: Pass `signal: req.signal` so Ctrl-C cancels the HTTP request too.
  // HINT: If !res.ok → yield { type: "error", error: `${res.status}: ${await res.text()}` } and return.
  //       Read the body: it says exactly what's wrong. Common ones: 401 bad key,
  //       402 out of credits (or max_tokens costs more than you have left),
  //       429 rate limited, 400 bad model slug or field.
  // HINT: Otherwise: yield* eventsFromOpenAIStream(parseSSE(res.body!))
  // HINT: Wrap it in try/catch and yield an error event on network failure.
  //       If req.signal?.aborted, yield { type: "error", error: "aborted" }.
  // LATER: retry 429 / 502 / 503 with exponential backoff, honoring `retry-after`.
  async *stream(req: ProviderRequest): AsyncGenerator<StreamEvent> {
    throw new Error("TODO(1.2d): OpenRouterProvider.stream");
  }
}
