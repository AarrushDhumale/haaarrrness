import { describe, expect, test } from "bun:test";
import {
  ANTHROPIC_VERSION,
  AnthropicProvider,
  buildRequestBody,
  eventsFromAnthropicStream,
  toAnthropicMessages,
  toAnthropicTools,
} from "../src/providers/anthropic.ts";
import type { ProviderRequest, StreamEvent, ToolSpec } from "../src/providers/provider.ts";
import type { Message } from "../src/types.ts";
import { collect, fixtureEvents, readFixture, streamOf } from "./helpers.ts";

const readSpec: ToolSpec = {
  name: "read_file",
  description: "Read a file",
  inputSchema: { type: "object", properties: { path: { type: "string" } }, required: ["path"] },
};

const history: Message[] = [
  { role: "user", content: [{ type: "text", text: "read the readme" }] },
  {
    role: "assistant",
    content: [
      { type: "thinking", thinking: "I should read it.", signature: "sig123" },
      { type: "text", text: "Reading." },
      { type: "tool_use", id: "toolu_1", name: "read_file", input: { path: "README.md" } },
    ],
  },
  {
    role: "user",
    content: [{ type: "tool_result", tool_use_id: "toolu_1", content: "# Hello" }],
  },
];

function baseReq(over: Partial<ProviderRequest> = {}): ProviderRequest {
  return {
    model: "claude-opus-5-5",
    system: "You are a test.",
    messages: history,
    tools: [readSpec],
    maxTokens: 1000,
    ...over,
  };
}

async function eventsFor(fixture: string): Promise<StreamEvent[]> {
  return collect(eventsFromAnthropicStream(fixtureEvents(await readFixture(fixture))));
}

function done(events: StreamEvent[]) {
  const d = events.filter((e) => e.type === "message_done");
  expect(d).toHaveLength(1);
  return d[0] as Extract<StreamEvent, { type: "message_done" }>;
}

describe("TODO(3.3a) request building", () => {
  test("toAnthropicTools uses snake_case input_schema and eager streaming", () => {
    expect(toAnthropicTools([readSpec])).toEqual([
      {
        name: "read_file",
        description: "Read a file",
        input_schema: readSpec.inputSchema,
        eager_input_streaming: true,
      },
    ]);
  });

  test("toAnthropicMessages round-trips every block type", () => {
    expect(toAnthropicMessages(history)).toEqual([
      { role: "user", content: [{ type: "text", text: "read the readme" }] },
      {
        role: "assistant",
        content: [
          { type: "thinking", thinking: "I should read it.", signature: "sig123" },
          { type: "text", text: "Reading." },
          { type: "tool_use", id: "toolu_1", name: "read_file", input: { path: "README.md" } },
        ],
      },
      { role: "user", content: [{ type: "tool_result", tool_use_id: "toolu_1", content: "# Hello" }] },
    ]);
  });

  test("toAnthropicMessages keeps is_error only when set", () => {
    const out = toAnthropicMessages([
      {
        role: "user",
        content: [
          { type: "tool_result", tool_use_id: "a", content: "boom", is_error: true },
          { type: "tool_result", tool_use_id: "b", content: "ok" },
        ],
      },
    ]);
    const blocks = out[0]!.content as Record<string, unknown>[];
    expect(blocks[0]!.is_error).toBe(true);
    expect("is_error" in blocks[1]!).toBe(false);
  });

  test("buildRequestBody has the core fields", () => {
    const body = buildRequestBody(baseReq({ effort: "high" }));
    expect(body.model).toBe("claude-opus-5-5");
    expect(body.max_tokens).toBe(1000);
    expect(body.stream).toBe(true);
    expect(body.thinking).toEqual({ type: "adaptive" });
    expect(body.output_config).toEqual({ effort: "high" });
    expect(body.tools).toEqual(toAnthropicTools([readSpec]));
    expect((body.messages as unknown[]).length).toBe(3);
    expect(JSON.stringify(body.system)).toContain("You are a test.");
  });

  test("buildRequestBody omits tools when empty and effort when unset", () => {
    const body = buildRequestBody(baseReq({ tools: [] }));
    expect("tools" in body).toBe(false);
    expect("output_config" in body).toBe(false);
  });
});

describe("TODO(3.3d) prompt caching", () => {
  test("system is an array with cache_control", () => {
    const body = buildRequestBody(baseReq());
    expect(body.system).toEqual([
      { type: "text", text: "You are a test.", cache_control: { type: "ephemeral" } },
    ]);
  });

  test("last block of last message gets cache_control, without mutating input", () => {
    const before = structuredClone(history);
    const body = buildRequestBody(baseReq());
    const msgs = body.messages as { content: Record<string, unknown>[] }[];
    expect(msgs.at(-1)!.content.at(-1)!.cache_control).toEqual({ type: "ephemeral" });
    // only ONE message block is marked
    const marked = msgs.flatMap((m) => m.content).filter((b) => b.cache_control);
    expect(marked).toHaveLength(1);
    expect(history).toEqual(before);
  });
});

describe("TODO(3.3b) eventsFromAnthropicStream", () => {
  test("text-only stream", async () => {
    const events = await eventsFor("anthropic-text.sse");
    const deltas = events.filter((e) => e.type === "text_delta").map((e) => (e as { text: string }).text);
    expect(deltas).toEqual(["Hello", " world"]);
    const d = done(events);
    expect(d.message).toEqual({ role: "assistant", content: [{ type: "text", text: "Hello world" }] });
    expect(d.stopReason).toBe("end_turn");
    expect(d.usage).toMatchObject({ inputTokens: 25, outputTokens: 15 });
    expect(events.at(-1)!.type).toBe("message_done");
  });

  test("thinking + text + tool call with split JSON", async () => {
    const events = await eventsFor("anthropic-tool-call.sse");
    expect(events.filter((e) => e.type === "thinking_delta")).toHaveLength(2);
    expect(events).toContainEqual({ type: "tool_call_start", id: "toolu_01A", name: "read_file" });
    expect(events.filter((e) => e.type === "tool_call_delta").length).toBeGreaterThanOrEqual(3);

    const d = done(events);
    expect(d.stopReason).toBe("tool_use");
    expect(d.message.content).toEqual([
      {
        type: "thinking",
        thinking: "The user wants the README. I will read it.",
        signature: "EqQBCgIYAhIM1gbcDa9GJwZA2b3hGgxBdjrkzLoky3dl1pkiMOYds",
      },
      { type: "text", text: "Let me look." },
      { type: "tool_use", id: "toolu_01A", name: "read_file", input: { path: "README.md", limit: 50 } },
    ]);
    expect(d.usage).toEqual({ inputTokens: 662, outputTokens: 89, cacheReadTokens: 100, cacheWriteTokens: 50 });
  });

  test("parallel tool calls; a no-arg tool parses as {}; unicode survives", async () => {
    const d = done(await eventsFor("anthropic-parallel.sse"));
    expect(d.message.content).toEqual([
      { type: "tool_use", id: "toolu_01L", name: "list_files", input: {} },
      { type: "tool_use", id: "toolu_01B", name: "bash", input: { command: 'echo "héllo ✓"' } },
    ]);
  });

  test("invalid tool JSON becomes { _parse_error, _raw } instead of throwing", async () => {
    const sse = [
      'data: {"type":"message_start","message":{"usage":{"input_tokens":1,"output_tokens":1}}}',
      'data: {"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"t1","name":"write_file","input":{}}}',
      'data: {"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"{\\"path\\": \\"a.txt\\", \\"content\\": \\"trunc"}}',
      'data: {"type":"content_block_stop","index":0}',
      'data: {"type":"message_delta","delta":{"stop_reason":"max_tokens"},"usage":{"output_tokens":9}}',
      'data: {"type":"message_stop"}',
    ].join("\n\n") + "\n\n";
    const d = done(await collect(eventsFromAnthropicStream(fixtureEvents(sse))));
    expect(d.stopReason).toBe("max_tokens");
    const block = d.message.content[0] as { type: string; input: Record<string, unknown> };
    expect(block.type).toBe("tool_use");
    expect(typeof block.input._parse_error).toBe("string");
    expect(block.input._raw).toBe('{"path": "a.txt", "content": "trunc');
  });

  test("unknown stop reasons map to end_turn; unknown block types are skipped", async () => {
    const sse = [
      'data: {"type":"message_start","message":{"usage":{"input_tokens":1,"output_tokens":1}}}',
      'data: {"type":"content_block_start","index":0,"content_block":{"type":"redacted_thinking","data":"xyz"}}',
      'data: {"type":"content_block_stop","index":0}',
      'data: {"type":"content_block_start","index":1,"content_block":{"type":"text","text":""}}',
      'data: {"type":"content_block_delta","index":1,"delta":{"type":"text_delta","text":"hi"}}',
      'data: {"type":"content_block_stop","index":1}',
      'data: {"type":"message_delta","delta":{"stop_reason":"stop_sequence"},"usage":{"output_tokens":2}}',
      'data: {"type":"message_stop"}',
    ].join("\n\n") + "\n\n";
    const d = done(await collect(eventsFromAnthropicStream(fixtureEvents(sse))));
    expect(d.stopReason).toBe("end_turn");
    expect(d.message.content).toEqual([{ type: "text", text: "hi" }]);
  });

  test("an error event becomes { type: 'error' }", async () => {
    const sse =
      'data: {"type":"message_start","message":{"usage":{"input_tokens":1,"output_tokens":1}}}\n\n' +
      'event: error\ndata: {"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}\n\n';
    const events = await collect(eventsFromAnthropicStream(fixtureEvents(sse)));
    const err = events.find((e) => e.type === "error") as { error: string } | undefined;
    expect(err).toBeDefined();
    expect(err!.error).toContain("Overloaded");
    expect(events.some((e) => e.type === "message_done")).toBe(false);
  });
});

describe("TODO(3.3c) AnthropicProvider", () => {
  function fakeFetch(status: number, body: string, seen: { url?: string; init?: RequestInit }) {
    return (async (url: string | URL | Request, init?: RequestInit) => {
      seen.url = String(url);
      seen.init = init;
      return new Response(status === 200 ? streamOf(body, 17) : body, {
        status,
        headers: { "content-type": "text/event-stream" },
      });
    }) as unknown as typeof fetch;
  }

  test("POSTs to /v1/messages with the right headers and streams events", async () => {
    const seen: { url?: string; init?: RequestInit } = {};
    const p = new AnthropicProvider({
      apiKey: "sk-test",
      baseUrl: "http://localhost:9999",
      fetch: fakeFetch(200, await readFixture("anthropic-text.sse"), seen),
    });
    const events = await collect(p.stream(baseReq()));
    expect(seen.url).toBe("http://localhost:9999/v1/messages");
    expect(seen.init?.method).toBe("POST");
    const headers = new Headers(seen.init?.headers);
    expect(headers.get("x-api-key")).toBe("sk-test");
    expect(headers.get("anthropic-version")).toBe(ANTHROPIC_VERSION);
    expect(headers.get("content-type")).toBe("application/json");
    expect(JSON.parse(String(seen.init?.body)).stream).toBe(true);
    expect(done(events).message.content).toEqual([{ type: "text", text: "Hello world" }]);
  });

  test("uses a Bearer token when given authToken", async () => {
    const seen: { url?: string; init?: RequestInit } = {};
    const p = new AnthropicProvider({
      authToken: "tok",
      fetch: fakeFetch(200, await readFixture("anthropic-text.sse"), seen),
    });
    await collect(p.stream(baseReq()));
    expect(seen.url).toBe("https://api.anthropic.com/v1/messages");
    const headers = new Headers(seen.init?.headers);
    expect(headers.get("authorization")).toBe("Bearer tok");
    expect(headers.get("x-api-key")).toBeNull();
  });

  test("HTTP errors become an error event that includes status and body", async () => {
    const seen: { url?: string; init?: RequestInit } = {};
    const p = new AnthropicProvider({
      apiKey: "k",
      fetch: fakeFetch(400, '{"error":{"message":"max_tokens: too large"}}', seen),
    });
    const events = await collect(p.stream(baseReq()));
    expect(events).toHaveLength(1);
    const e = events[0] as { type: string; error: string };
    expect(e.type).toBe("error");
    expect(e.error).toContain("400");
    expect(e.error).toContain("max_tokens: too large");
  });

  test("network failures become an error event (no throw)", async () => {
    const p = new AnthropicProvider({
      apiKey: "k",
      fetch: (async () => {
        throw new Error("ECONNREFUSED");
      }) as unknown as typeof fetch,
    });
    const events = await collect(p.stream(baseReq()));
    expect(events[0]!.type).toBe("error");
  });
});
