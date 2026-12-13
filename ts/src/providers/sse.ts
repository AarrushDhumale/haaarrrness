// ─────────────────────────────────────────────────────────────────────────────
// sse.ts — parse a Server-Sent Events (text/event-stream) body.   [YOU: 1.2]
//
// OpenRouter, OpenAI and Anthropic all stream responses as SSE. The wire format:
//
//   event: content_block_delta\n        ← optional (OpenRouter doesn't send it)
//   data: {"type":"content_block_delta",...}\n
//   \n                                   ← a blank line ends one event
//
//   : OPENROUTER PROCESSING\n           ← a comment (keep-alive): ignore it
//   data: line one\n
//   data: line two\n                     ← multiple data lines are joined with "\n"
//   \n
//
// READ: developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events
//       (section "Event stream format")
// ─────────────────────────────────────────────────────────────────────────────

export interface SSEEvent {
  /** Value of the `event:` field, if any. */
  event?: string;
  /** All `data:` lines of this event joined with "\n". */
  data: string;
}

// TODO(1.2a): Implement parseSSE.
//
// HINT: The network hands you arbitrary CHUNKS of bytes. A chunk can end in the
//       middle of a line — or even in the middle of a multi-byte UTF-8 char.
//       So: keep a string `buffer`, append each decoded chunk, and only process
//       COMPLETE lines (everything up to the last "\n"). Keep the rest buffered.
// HINT: Decode with ONE TextDecoder and `decoder.decode(chunk, { stream: true })`
//       — the `stream: true` flag is what handles split UTF-8 characters.
// HINT: Lines may end in "\r\n". Strip a trailing "\r".
// HINT: Per line:
//         ""               → dispatch the current event (if it has data), then reset
//         starts with ":"  → comment, skip
//         "field: value"   → split on the FIRST ":"; drop ONE leading space from value
//         field "event"    → remember event name
//         field "data"     → push value onto a data-lines array
// HINT: When the stream ends, dispatch any final event that wasn't followed by a blank line.
// GOTCHA: An event with no data lines is not dispatched.
//
// TEST: bun test tests/sse.test.ts
export async function* parseSSE(body: ReadableStream<Uint8Array>): AsyncGenerator<SSEEvent> {
  throw new Error("TODO(1.2a): parseSSE");
}
