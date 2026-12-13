import { describe, expect, test } from "bun:test";
import { parseSSE } from "../src/providers/sse.ts";
import { collect, readFixture, streamOf } from "./helpers.ts";

describe("TODO(1.2a) parseSSE", () => {
  test("parses event + data pairs", async () => {
    const out = await collect(parseSSE(streamOf("event: a\ndata: 1\n\nevent: b\ndata: 2\n\n")));
    expect(out).toEqual([
      { event: "a", data: "1" },
      { event: "b", data: "2" },
    ]);
  });

  test("event field is optional", async () => {
    const out = await collect(parseSSE(streamOf("data: hello\n\n")));
    expect(out).toHaveLength(1);
    expect(out[0]!.data).toBe("hello");
    expect(out[0]!.event).toBeUndefined();
  });

  test("joins multiple data lines with \\n", async () => {
    const out = await collect(parseSSE(streamOf("data: line one\ndata: line two\n\n")));
    expect(out).toEqual([{ data: "line one\nline two" }]);
  });

  test("ignores comment lines", async () => {
    const out = await collect(parseSSE(streamOf(": keep-alive\ndata: x\n\n: another\n\n")));
    expect(out).toEqual([{ data: "x" }]);
  });

  test("handles CRLF line endings", async () => {
    const out = await collect(parseSSE(streamOf("event: a\r\ndata: 1\r\n\r\n")));
    expect(out).toEqual([{ event: "a", data: "1" }]);
  });

  test("strips only ONE leading space from values", async () => {
    const out = await collect(parseSSE(streamOf("data:no-space\n\ndata:  two-spaces\n\n")));
    expect(out.map((e) => e.data)).toEqual(["no-space", " two-spaces"]);
  });

  test("splits on the FIRST colon only", async () => {
    const out = await collect(parseSSE(streamOf('data: {"a":"b:c"}\n\n')));
    expect(out[0]!.data).toBe('{"a":"b:c"}');
  });

  test("does not dispatch events without data", async () => {
    const out = await collect(parseSSE(streamOf("event: lonely\n\ndata: y\n\n")));
    expect(out).toEqual([{ data: "y" }]);
  });

  test("dispatches a final event with no trailing blank line", async () => {
    const out = await collect(parseSSE(streamOf("data: a\n\ndata: last")));
    expect(out.map((e) => e.data)).toEqual(["a", "last"]);
  });

  test("survives being chunked 1 byte at a time (incl. multi-byte UTF-8)", async () => {
    const text = "event: msg\ndata: héllo ✓ 🚀\n\nevent: msg\ndata: second\n\n";
    const whole = await collect(parseSSE(streamOf(text)));
    const chunked = await collect(parseSSE(streamOf(text, 1)));
    expect(chunked).toEqual(whole);
    expect(chunked[0]!.data).toBe("héllo ✓ 🚀");
  });

  test("parses a recorded OpenRouter stream: keep-alive comments dropped (any chunk size)", async () => {
    const text = await readFixture("openrouter-tool-call.sse");
    const whole = await collect(parseSSE(streamOf(text)));
    expect(whole.length).toBe(10);
    expect(whole.every((e) => !e.data.includes("OPENROUTER PROCESSING"))).toBe(true);
    expect(whole.at(-1)!.data).toBe("[DONE]");
    for (const size of [1, 3, 7, 64]) {
      expect(await collect(parseSSE(streamOf(text, size)))).toEqual(whole);
    }
  });

  test("parses a recorded Anthropic stream (any chunk size)", async () => {
    const text = await readFixture("anthropic-tool-call.sse");
    const whole = await collect(parseSSE(streamOf(text)));
    expect(whole.length).toBe(17);
    expect(whole[0]!.event).toBe("message_start");
    expect(whole.at(-1)!.event).toBe("message_stop");
    for (const size of [1, 3, 7, 64]) {
      expect(await collect(parseSSE(streamOf(text, size)))).toEqual(whole);
    }
  });
});
