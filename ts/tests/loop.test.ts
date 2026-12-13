import { describe, expect, test } from "bun:test";
import { executeToolCall, runTurn, type AgentOptions } from "../src/agent/loop.ts";
import { newToolContext, ToolError, ToolRegistry, type Tool } from "../src/tools/tool.ts";
import type { Message, ToolResultBlock, ToolUseBlock } from "../src/types.ts";
import { FakeProvider, type Scripted } from "./helpers.ts";

// ── fake tools ──────────────────────────────────────────────────────────────
const echoTool: Tool<{ text: string }> = {
  name: "echo",
  description: "Echo text back",
  inputSchema: { type: "object", properties: { text: { type: "string" } }, required: ["text"] },
  async execute(input) {
    return `echo: ${input.text}`;
  },
};

const failTool: Tool = {
  name: "fail",
  description: "Always fails",
  inputSchema: { type: "object", properties: {} },
  async execute() {
    throw new ToolError("it broke");
  },
};

const call = (id: string, name: string, input: Record<string, unknown> = {}): ToolUseBlock => ({
  type: "tool_use",
  id,
  name,
  input,
});
const assistant = (...content: Message["content"]): Message => ({ role: "assistant", content });
const say = (t: string): Message => assistant({ type: "text", text: t });

function opts(replies: Scripted[], over: Partial<AgentOptions> = {}) {
  const provider = new FakeProvider(replies);
  const o: AgentOptions = {
    provider,
    model: "test-model",
    system: "sys",
    tools: new ToolRegistry([echoTool, failTool]),
    ctx: newToolContext("/tmp"),
    ...over,
  };
  return { o, provider };
}

describe("TODO(1.3a) executeToolCall", () => {
  test("runs the tool and returns a matching tool_result", async () => {
    const { o } = opts([]);
    expect(await executeToolCall(call("t1", "echo", { text: "hi" }), o)).toEqual({
      type: "tool_result",
      tool_use_id: "t1",
      content: "echo: hi",
    });
  });

  test("unknown tool → is_error listing available tools", async () => {
    const { o } = opts([]);
    const r = await executeToolCall(call("t1", "nope"), o);
    expect(r.is_error).toBe(true);
    expect(r.tool_use_id).toBe("t1");
    expect(r.content).toContain("Unknown tool: nope");
    expect(r.content).toContain("echo");
  });

  test("_parse_error input → is_error", async () => {
    const { o } = opts([]);
    const r = await executeToolCall(call("t1", "echo", { _parse_error: "Unexpected end", _raw: '{"te' }), o);
    expect(r.is_error).toBe(true);
    expect(r.content).toContain("Invalid JSON");
  });

  test("missing required field → is_error naming the field", async () => {
    const { o } = opts([]);
    const r = await executeToolCall(call("t1", "echo", {}), o);
    expect(r.is_error).toBe(true);
    expect(r.content).toContain("text");
  });

  test("thrown errors become is_error results (never throws)", async () => {
    const { o } = opts([]);
    const r = await executeToolCall(call("t1", "fail"), o);
    expect(r).toEqual({ type: "tool_result", tool_use_id: "t1", content: expect.stringContaining("it broke"), is_error: true });
  });

  test("permission denied → is_error and the tool does NOT run", async () => {
    let ran = false;
    const spy: Tool = { ...echoTool, name: "spy", async execute() { ran = true; return "ran"; } };
    const { o } = opts([], {
      tools: new ToolRegistry([spy]),
      permissions: { check: async () => false },
    });
    const r = await executeToolCall(call("t1", "spy", { text: "x" }), o);
    expect(ran).toBe(false);
    expect(r.is_error).toBe(true);
    expect(r.content).toContain("Permission denied");
  });
});

describe("TODO(1.3b) runTurn", () => {
  test("plain text reply: one model call, history = [user, assistant]", async () => {
    const { o, provider } = opts([{ message: say("Hello!") }]);
    const history: Message[] = [];
    const r = await runTurn(history, "hi", o);
    expect(r.stopReason).toBe("end_turn");
    expect(r.iterations).toBe(1);
    expect(history).toEqual([{ role: "user", content: [{ type: "text", text: "hi" }] }, say("Hello!")]);
    expect(provider.requests[0]!.model).toBe("test-model");
    expect(provider.requests[0]!.system).toBe("sys");
    expect(provider.requests[0]!.tools.map((t) => t.name)).toEqual(["echo", "fail"]);
  });

  test("tool call → tool result → final answer", async () => {
    const { o, provider } = opts([
      { message: assistant(call("t1", "echo", { text: "yo" })) },
      { message: say("Done.") },
    ]);
    const history: Message[] = [];
    const r = await runTurn(history, "go", o);
    expect(r.stopReason).toBe("end_turn");
    expect(r.iterations).toBe(2);
    expect(history).toHaveLength(4);
    expect(history[2]).toEqual({
      role: "user",
      content: [{ type: "tool_result", tool_use_id: "t1", content: "echo: yo" }],
    });
    // the 2nd request saw the tool result
    expect(provider.requests[1]!.messages).toHaveLength(3);
  });

  test("parallel calls → ONE user message with results in call order", async () => {
    const { o } = opts([
      { message: assistant(call("a", "echo", { text: "1" }), call("b", "fail"), call("c", "echo", { text: "3" })) },
      { message: say("ok") },
    ]);
    const history: Message[] = [];
    await runTurn(history, "go", o);
    const results = history[2]!.content as ToolResultBlock[];
    expect(results.map((b) => b.tool_use_id)).toEqual(["a", "b", "c"]);
    expect(results[1]!.is_error).toBe(true);
  });

  test("accepts a Message as input and appends to existing history", async () => {
    const { o } = opts([{ message: say("again") }]);
    const history: Message[] = [{ role: "user", content: [{ type: "text", text: "old" }] }, say("old reply")];
    await runTurn(history, { role: "user", content: [{ type: "text", text: "new" }] }, o);
    expect(history).toHaveLength(4);
  });

  test("sums usage across iterations", async () => {
    const { o } = opts([
      { message: assistant(call("t1", "echo", { text: "x" })), usage: { inputTokens: 100, outputTokens: 10 } },
      { message: say("ok"), usage: { inputTokens: 200, outputTokens: 20 } },
    ]);
    const r = await runTurn([], "go", o);
    expect(r.usage.inputTokens).toBe(300);
    expect(r.usage.outputTokens).toBe(30);
  });

  test("callbacks: onEvent, onToolStart/End, and onMessage for every appended message", async () => {
    const seen: string[] = [];
    const appended: Message[] = [];
    const { o } = opts([{ message: assistant(call("t1", "echo", { text: "x" })) }, { message: say("ok") }], {
      callbacks: {
        onEvent: (e) => seen.push(`event:${e.type}`),
        onToolStart: (c) => seen.push(`start:${c.id}`),
        onToolEnd: (c) => seen.push(`end:${c.id}`),
        onMessage: async (m) => {
          appended.push(m);
        },
      },
    });
    const history: Message[] = [];
    await runTurn(history, "go", o);
    expect(seen).toContain("start:t1");
    expect(seen.indexOf("start:t1")).toBeLessThan(seen.indexOf("end:t1"));
    expect(seen).toContain("event:message_done");
    expect(appended).toEqual(history);
  });

  test("provider error → stopReason 'error' with the message", async () => {
    const { o } = opts([{ error: "529: overloaded" }]);
    const r = await runTurn([], "go", o);
    expect(r.stopReason).toBe("error");
    expect(r.error).toContain("overloaded");
  });

  test("max_tokens with a (truncated) tool call: tools do NOT run", async () => {
    let ran = false;
    const spy: Tool = { ...echoTool, name: "spy", async execute() { ran = true; return "ran"; } };
    const { o } = opts(
      [{ message: assistant(call("t1", "spy", { text: "x" })), stopReason: "max_tokens" }],
      { tools: new ToolRegistry([spy]) },
    );
    const r = await runTurn([], "go", o);
    expect(r.stopReason).toBe("max_tokens");
    expect(ran).toBe(false);
  });

  test("stops at maxIterations", async () => {
    const loopForever: Scripted[] = Array.from({ length: 5 }, (_, i) => ({
      message: assistant(call(`t${i}`, "echo", { text: "again" })),
    }));
    const { o } = opts(loopForever, { maxIterations: 3 });
    const history: Message[] = [];
    const r = await runTurn(history, "go", o);
    expect(r.stopReason).toBe("max_iterations");
    expect(r.iterations).toBe(3);
    // every tool_use still has its tool_result
    expect(history.at(-1)!.content[0]!.type).toBe("tool_result");
  });
});

describe("TODO(2.5) interrupts", () => {
  test("already-aborted signal → 'aborted' without calling the model", async () => {
    const ac = new AbortController();
    ac.abort();
    const { o, provider } = opts([{ message: say("never") }], { signal: ac.signal });
    const r = await runTurn([], "go", o);
    expect(r.stopReason).toBe("aborted");
    expect(provider.requests).toHaveLength(0);
  });

  test("abort during the model call → every pending tool_use gets an 'Interrupted' result", async () => {
    const ac = new AbortController();
    let ran = false;
    const spy: Tool = { ...echoTool, name: "spy", async execute() { ran = true; return "ran"; } };
    const { o } = opts(
      [
        {
          message: assistant(call("a", "spy", { text: "1" }), call("b", "spy", { text: "2" })),
          onRequest: () => ac.abort(),
        },
      ],
      { tools: new ToolRegistry([spy]), signal: ac.signal },
    );
    const history: Message[] = [];
    const r = await runTurn(history, "go", o);
    expect(r.stopReason).toBe("aborted");
    expect(ran).toBe(false);
    const last = history.at(-1)!;
    expect(last.role).toBe("user");
    const results = last.content as ToolResultBlock[];
    expect(results.map((b) => b.tool_use_id)).toEqual(["a", "b"]);
    for (const b of results) {
      expect(b.is_error).toBe(true);
      expect(b.content).toContain("Interrupted");
    }
  });

  test("provider error after abort → 'aborted', not 'error'", async () => {
    const ac = new AbortController();
    const { o } = opts([{ error: "aborted", onRequest: () => ac.abort() }], { signal: ac.signal });
    const r = await runTurn([], "go", o);
    expect(r.stopReason).toBe("aborted");
  });
});
