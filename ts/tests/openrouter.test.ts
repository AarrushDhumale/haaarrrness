import { describe, expect, test } from "bun:test";
import {
  OPENROUTER_BASE_URL,
  OpenRouterProvider,
  buildRequestBody,
  eventsFromOpenAIStream,
  toOpenAIMessages,
  toOpenAITools,
} from "../src/providers/openrouter.ts";
import type { ProviderRequest, StreamEvent, ToolSpec } from "../src/providers/provider.ts";
import type { Message } from "../src/types.ts";
import { collect, fixtureEvents, readFixture, streamOf } from "./helpers.ts";

const spec: ToolSpec = {
  name: "read_file",
  description: "Read a file",
  inputSchema: { type: "object", properties: { path: { type: "string" } }, required: ["path"] },
};

function baseReq(over: Partial<ProviderRequest> = {}): ProviderRequest {
  return {
    model: "openai/gpt-test",
    system: "sys",
    messages: [{ role: "user", content: [{ type: "text", text: "hi" }] }],
    tools: [spec],
    maxTokens: 1000,
    ...over,
  };
}

async function eventsFor(fixture: string): Promise<StreamEvent[]> {
  return collect(eventsFromOpenAIStream(fixtureEvents(await readFixture(fixture))));
}

function done(events: StreamEvent[]) {
  const d = events.filter((e) => e.type === "message_done");
  expect(d).toHaveLength(1);
  return d[0] as Extract<StreamEvent, { type: "message_done" }>;
}

const textOfEvents = (events: StreamEvent[], type: "text_delta" | "thinking_delta") =>
  events
    .filter((e) => e.type === type)
    .map((e) => (e as { text: string }).text)
    .join("");

describe("TODO(1.2b) request building", () => {
  test("toOpenAITools", () => {
    expect(toOpenAITools([spec])).toEqual([
      { type: "function", function: { name: "read_file", description: "Read a file", parameters: spec.inputSchema } },
    ]);
  });

  test("toOpenAIMessages handles system, tool calls, tool results and skips plain thinking", () => {
    const messages: Message[] = [
      { role: "user", content: [{ type: "text", text: "hi" }] },
      {
        role: "assistant",
        content: [
          { type: "thinking", thinking: "hmm", signature: "s" },
          { type: "text", text: "Reading two files." },
          { type: "tool_use", id: "c1", name: "read_file", input: { path: "a" } },
          { type: "tool_use", id: "c2", name: "read_file", input: { path: "b" } },
        ],
      },
      {
        role: "user",
        content: [
          { type: "tool_result", tool_use_id: "c1", content: "A" },
          { type: "tool_result", tool_use_id: "c2", content: "B", is_error: true },
        ],
      },
      { role: "assistant", content: [{ type: "text", text: "Done." }] },
    ];
    expect(toOpenAIMessages("sys", messages)).toEqual([
      { role: "system", content: "sys" },
      { role: "user", content: "hi" },
      {
        role: "assistant",
        content: "Reading two files.",
        tool_calls: [
          { id: "c1", type: "function", function: { name: "read_file", arguments: '{"path":"a"}' } },
          { id: "c2", type: "function", function: { name: "read_file", arguments: '{"path":"b"}' } },
        ],
      },
      { role: "tool", tool_call_id: "c1", content: "A" },
      { role: "tool", tool_call_id: "c2", content: "B" },
      { role: "assistant", content: "Done." },
    ]);
  });

  test("assistant message with only tool calls has content null", () => {
    const out = toOpenAIMessages("s", [
      { role: "assistant", content: [{ type: "tool_use", id: "x", name: "list_files", input: {} }] },
    ]);
    expect(out[1]).toEqual({
      role: "assistant",
      content: null,
      tool_calls: [{ id: "x", type: "function", function: { name: "list_files", arguments: "{}" } }],
    });
  });

  test("tool results come before any user text in the same message", () => {
    const out = toOpenAIMessages("s", [
      {
        role: "user",
        content: [
          { type: "text", text: "also, hurry" },
          { type: "tool_result", tool_use_id: "c1", content: "A" },
        ],
      },
    ]);
    expect(out.slice(1)).toEqual([
      { role: "tool", tool_call_id: "c1", content: "A" },
      { role: "user", content: "also, hurry" },
    ]);
  });

  test("buildRequestBody has the basics and nothing extra", () => {
    const body = buildRequestBody(baseReq());
    expect(body).toMatchObject({ model: "openai/gpt-test", max_tokens: 1000, stream: true });
    expect(body.messages).toEqual(toOpenAIMessages("sys", baseReq().messages));
    expect(body.tools).toEqual(toOpenAITools([spec]));
    expect(body).not.toHaveProperty("stream_options");
    expect(body).not.toHaveProperty("usage");
  });

  test("buildRequestBody omits tools when there are none", () => {
    expect(buildRequestBody(baseReq({ tools: [] }))).not.toHaveProperty("tools");
  });
});

describe("TODO(1.2c) eventsFromOpenAIStream", () => {
  test("recorded tool-call stream (with keep-alive comments)", async () => {
    const events = await eventsFor("openrouter-tool-call.sse");
    expect(textOfEvents(events, "text_delta")).toBe("Checking the file.");
    expect(events).not.toContainEqual({ type: "text_delta", text: "" });
    expect(events).toContainEqual({ type: "tool_call_start", id: "toolu_01abc", name: "read_file" });
    expect(events).toContainEqual({ type: "tool_call_start", id: "toolu_01def", name: "list_files" });
    expect(events).toContainEqual({ type: "tool_call_delta", id: "toolu_01abc", partialJson: '{"path":' });
    const d = done(events);
    expect(d.stopReason).toBe("tool_use");
    expect(d.message).toEqual({
      role: "assistant",
      content: [
        { type: "text", text: "Checking the file." },
        { type: "tool_use", id: "toolu_01abc", name: "read_file", input: { path: "src/a.ts" } },
        { type: "tool_use", id: "toolu_01def", name: "list_files", input: {} },
      ],
    });
    expect(d.usage).toEqual({
      inputTokens: 1200,
      outputTokens: 30,
      cacheReadTokens: 1000,
      cacheWriteTokens: 150,
      costUsd: 0.00405,
    });
  });

  test("message_done is the last event", async () => {
    const events = await eventsFor("openrouter-tool-call.sse");
    expect(events.at(-1)!.type).toBe("message_done");
  });

  test("finish_reason mapping", async () => {
    const cases: [string, string][] = [
      ["stop", "end_turn"],
      ["length", "max_tokens"],
      ["content_filter", "refusal"],
      ["something_new", "end_turn"],
    ];
    for (const [finish, expected] of cases) {
      const sse =
        `data: {"choices":[{"index":0,"delta":{"content":"x"},"finish_reason":null}]}\n\n` +
        `data: {"choices":[{"index":0,"delta":{},"finish_reason":"${finish}"}]}\n\n` +
        `data: {"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":1}}\n\n` +
        `data: [DONE]\n\n`;
      const d = done(await collect(eventsFromOpenAIStream(fixtureEvents(sse))));
      expect(d.stopReason).toBe(expected as never);
      expect(d.message.content).toEqual([{ type: "text", text: "x" }]);
      expect(d.usage).toEqual({ inputTokens: 3, outputTokens: 1 });
    }
  });

  test("invalid tool JSON becomes { _parse_error, _raw } instead of throwing", async () => {
    const sse =
      `data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"write_file","arguments":"{\\"path\\": \\"a"}}]},"finish_reason":null}]}\n\n` +
      `data: {"choices":[{"index":0,"delta":{},"finish_reason":"length"}]}\n\n` +
      `data: [DONE]\n\n`;
    const d = done(await collect(eventsFromOpenAIStream(fixtureEvents(sse))));
    expect(d.stopReason).toBe("max_tokens");
    const block = d.message.content[0] as { type: string; input: Record<string, unknown> };
    expect(block.type).toBe("tool_use");
    expect(typeof block.input._parse_error).toBe("string");
    expect(block.input._raw).toBe('{"path": "a');
  });

  test("stream that ends without [DONE] still finishes", async () => {
    const sse = `data: {"choices":[{"index":0,"delta":{"content":"hi"},"finish_reason":"stop"}]}\n\n`;
    const d = done(await collect(eventsFromOpenAIStream(fixtureEvents(sse))));
    expect(d.message.content).toEqual([{ type: "text", text: "hi" }]);
  });

  test("a mid-stream error becomes { type: 'error' } and no message_done", async () => {
    const events = await eventsFor("openrouter-error.sse");
    expect(events).toContainEqual({ type: "text_delta", text: "Partial" });
    const err = events.find((e) => e.type === "error") as { error: string } | undefined;
    expect(err).toBeDefined();
    expect(err!.error).toContain("Provider returned error");
    expect(events.some((e) => e.type === "message_done")).toBe(false);
  });
});

describe("TODO(1.2d) OpenRouterProvider", () => {
  function fakeFetch(status: number, body: string, seen: { url?: string; init?: RequestInit }) {
    return (async (u: string, i: RequestInit) => {
      seen.url = String(u);
      seen.init = i;
      return new Response(status === 200 ? streamOf(body, 13) : body, { status });
    }) as unknown as typeof fetch;
  }

  test("POSTs to OpenRouter's /chat/completions with bearer auth and attribution", async () => {
    const seen: { url?: string; init?: RequestInit } = {};
    const p = new OpenRouterProvider({
      apiKey: "sk-or-test",
      appName: "haaarrr",
      appUrl: "https://github.com/me/haaarrr",
      fetch: fakeFetch(200, await readFixture("openrouter-tool-call.sse"), seen),
    });
    const events = await collect(p.stream(baseReq()));
    expect(seen.url).toBe(`${OPENROUTER_BASE_URL}/chat/completions`);
    expect(seen.init?.method).toBe("POST");
    const headers = new Headers(seen.init?.headers);
    expect(headers.get("authorization")).toBe("Bearer sk-or-test");
    expect(headers.get("content-type")).toBe("application/json");
    expect(headers.get("x-openrouter-title")).toBe("haaarrr");
    expect(headers.get("http-referer")).toBe("https://github.com/me/haaarrr");
    expect(JSON.parse(String(seen.init?.body))).toEqual(buildRequestBody(baseReq()));
    expect(done(events).stopReason).toBe("tool_use");
  });

  test("custom baseUrl (e.g. Ollama) and no key → no auth header", async () => {
    const seen: { url?: string; init?: RequestInit } = {};
    const p = new OpenRouterProvider({
      baseUrl: "http://localhost:11434/v1",
      fetch: fakeFetch(200, await readFixture("openrouter-tool-call.sse"), seen),
    });
    await collect(p.stream(baseReq()));
    expect(seen.url).toBe("http://localhost:11434/v1/chat/completions");
    const headers = new Headers(seen.init?.headers);
    expect(headers.has("authorization")).toBe(false);
    expect(headers.has("x-openrouter-title")).toBe(false);
  });

  test("HTTP errors become an error event that includes status and body", async () => {
    const seen = {};
    const p = new OpenRouterProvider({
      apiKey: "k",
      fetch: fakeFetch(402, '{"error":{"code":402,"message":"Insufficient credits"}}', seen),
    });
    const events = await collect(p.stream(baseReq()));
    expect(events).toHaveLength(1);
    const e = events[0] as { type: string; error: string };
    expect(e.type).toBe("error");
    expect(e.error).toContain("402");
    expect(e.error).toContain("Insufficient credits");
  });

  test("network failures become an error event (no throw)", async () => {
    const p = new OpenRouterProvider({
      apiKey: "k",
      fetch: (async () => {
        throw new TypeError("fetch failed");
      }) as unknown as typeof fetch,
    });
    const events = await collect(p.stream(baseReq()));
    expect(events).toHaveLength(1);
    expect(events[0]!.type).toBe("error");
  });
});

describe("TODO(3.1) prompt caching", () => {
  test("anthropic/* models get top-level cache_control", () => {
    const body = buildRequestBody(baseReq({ model: "anthropic/claude-sonnet-5.5" }));
    expect(body.cache_control).toEqual({ type: "ephemeral" });
  });

  test("other models don't (they cache automatically)", () => {
    expect(buildRequestBody(baseReq({ model: "openai/gpt-test" }))).not.toHaveProperty("cache_control");
  });
});

describe("TODO(3.2) reasoning", () => {
  test("effort becomes reasoning.effort; no effort → no reasoning field", () => {
    expect(buildRequestBody(baseReq({ effort: "high" })).reasoning).toEqual({ effort: "high" });
    expect(buildRequestBody(baseReq())).not.toHaveProperty("reasoning");
  });

  test("streamed reasoning → thinking_delta + a thinking block with details", async () => {
    const events = await eventsFor("openrouter-reasoning.sse");
    expect(textOfEvents(events, "thinking_delta")).toBe("The user wants the README.");
    expect(textOfEvents(events, "text_delta")).toBe("On it.");
    const d = done(events);
    expect(d.stopReason).toBe("end_turn");
    expect(d.message.content).toEqual([
      {
        type: "thinking",
        thinking: "The user wants the README.",
        details: [
          { type: "reasoning.text", text: "The user wants ", format: "anthropic-claude-v1", index: 0 },
          { type: "reasoning.text", text: "the README.", format: "anthropic-claude-v1", index: 0 },
          { type: "reasoning.text", signature: "EqQBCgIYAhIM1gbcDa9G", format: "anthropic-claude-v1", index: 0 },
        ],
      },
      { type: "text", text: "On it." },
    ]);
  });

  test("reasoning_details are sent back unchanged on the assistant message", () => {
    const details = [{ type: "reasoning.encrypted", data: "abc", index: 0 }];
    const out = toOpenAIMessages("s", [
      {
        role: "assistant",
        content: [
          { type: "thinking", thinking: "", details },
          { type: "tool_use", id: "c1", name: "list_files", input: {} },
        ],
      },
    ]);
    expect(out[1]).toEqual({
      role: "assistant",
      content: null,
      tool_calls: [{ id: "c1", type: "function", function: { name: "list_files", arguments: "{}" } }],
      reasoning_details: details,
    });
  });
});
