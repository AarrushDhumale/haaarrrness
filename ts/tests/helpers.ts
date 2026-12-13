// Shared test helpers. [GIVEN] You don't need to change anything here.
import { mkdtempSync, realpathSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { SSEEvent } from "../src/providers/sse.ts";
import type { Provider, ProviderRequest, StreamEvent } from "../src/providers/provider.ts";
import type { Message, StopReason, Usage } from "../src/types.ts";

export const FIXTURES = join(import.meta.dir, "fixtures");

export async function readFixture(name: string): Promise<string> {
  return Bun.file(join(FIXTURES, name)).text();
}

/** A ReadableStream that delivers `bytes` in chunks of `chunkSize` bytes. */
export function streamOf(input: string | Uint8Array, chunkSize = 1 << 30): ReadableStream<Uint8Array> {
  const bytes = typeof input === "string" ? new TextEncoder().encode(input) : input;
  let pos = 0;
  return new ReadableStream({
    pull(controller) {
      if (pos >= bytes.length) return controller.close();
      controller.enqueue(bytes.slice(pos, pos + chunkSize));
      pos += chunkSize;
    },
  });
}

/**
 * A deliberately simple SSE splitter for WHOLE, well-formed fixture files.
 * It lets the provider tests run without depending on your parseSSE (1.2a).
 * (It doesn't handle chunking, comments or CRLF — that's your job in sse.ts.)
 */
export async function* fixtureEvents(text: string): AsyncGenerator<SSEEvent> {
  for (const raw of text.split("\n\n")) {
    let event: string | undefined;
    const data: string[] = [];
    for (const line of raw.split("\n")) {
      if (line.startsWith("event: ")) event = line.slice(7);
      else if (line.startsWith("data: ")) data.push(line.slice(6));
    }
    if (data.length) yield { event, data: data.join("\n") };
  }
}

export async function collect<T>(it: AsyncIterable<T>): Promise<T[]> {
  const out: T[] = [];
  for await (const x of it) out.push(x);
  return out;
}

/** A fresh temp directory (realpath'd: on macOS /tmp is a symlink). */
export function tempDir(prefix = "haaarrr-test-"): string {
  return realpathSync(mkdtempSync(join(tmpdir(), prefix)));
}

export const ZERO_USAGE: Usage = { inputTokens: 0, outputTokens: 0 };

/** One scripted model reply for FakeProvider. */
export interface Scripted {
  message?: Message;
  stopReason?: StopReason;
  usage?: Usage;
  /** If set, the stream yields this error instead of message_done. */
  error?: string;
  /** Called when this reply is requested (e.g. to abort mid-turn). */
  onRequest?: (req: ProviderRequest) => void;
}

/** A Provider that replays scripted replies and records every request. */
export class FakeProvider implements Provider {
  readonly name = "fake";
  requests: ProviderRequest[] = [];
  constructor(private replies: Scripted[]) {}

  async *stream(req: ProviderRequest): AsyncGenerator<StreamEvent> {
    // Snapshot the messages: the loop keeps mutating the same history array.
    this.requests.push({ ...req, messages: structuredClone(req.messages) });
    const r = this.replies.shift();
    if (!r) throw new Error("FakeProvider: no more scripted replies");
    r.onRequest?.(req);
    if (r.error) {
      yield { type: "error", error: r.error };
      return;
    }
    const message = r.message!;
    for (const b of message.content) if (b.type === "text") yield { type: "text_delta", text: b.text };
    yield {
      type: "message_done",
      message,
      stopReason: r.stopReason ?? (message.content.some((b) => b.type === "tool_use") ? "tool_use" : "end_turn"),
      usage: r.usage ?? { inputTokens: 10, outputTokens: 5 },
    };
  }
}
