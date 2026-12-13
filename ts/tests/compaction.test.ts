import { describe, expect, test } from "bun:test";
import {
  COMPACTION_REQUEST,
  compact,
  estimateTokens,
  shouldCompact,
  splitForCompaction,
  truncateToolResults,
} from "../src/agent/compaction.ts";
import { userText, type Message } from "../src/types.ts";
import { FakeProvider } from "./helpers.ts";

const say = (t: string): Message => ({ role: "assistant", content: [{ type: "text", text: t }] });
const useTool = (id: string): Message => ({
  role: "assistant",
  content: [
    { type: "thinking", thinking: "plan", signature: "sig" },
    { type: "tool_use", id, name: "bash", input: { command: "ls" } },
  ],
});
const result = (id: string, content: string): Message => ({
  role: "user",
  content: [{ type: "tool_result", tool_use_id: id, content }],
});

describe("TODO(4.2a) estimateTokens", () => {
  test("chars / 4, rounded up, over every block type", () => {
    expect(estimateTokens([])).toBe(0);
    expect(estimateTokens([userText("abcd")])).toBe(1);
    expect(estimateTokens([userText("abcde")])).toBe(2);
    // thinking "plan"(4) + "bash"(4) + '{"command":"ls"}'(16) = 24 → 6
    expect(estimateTokens([useTool("t")])).toBe(6);
    expect(estimateTokens([result("t", "x".repeat(40))])).toBe(10);
  });

  test("shouldCompact uses the threshold", () => {
    const msgs = [userText("x".repeat(400))]; // 100 tokens
    expect(shouldCompact(msgs, 200)).toBe(false);
    expect(shouldCompact(msgs, 130)).toBe(true);
  });
});

describe("TODO(4.2b) truncateToolResults", () => {
  test("truncates big results except in the last message, without mutating", () => {
    const big = "y".repeat(1000);
    const msgs = [userText("go"), useTool("a"), result("a", big), useTool("b"), result("b", big)];
    const before = structuredClone(msgs);
    const out = truncateToolResults(msgs, 100);
    expect(msgs).toEqual(before);
    const first = out[2]!.content[0] as { content: string };
    expect(first.content.length).toBeLessThan(200);
    expect(first.content).toContain("characters truncated");
    expect((out[4]!.content[0] as { content: string }).content).toBe(big);
    expect(out[0]).toEqual(msgs[0]!);
  });
});

describe("TODO(4.2c) splitForCompaction", () => {
  const history = [
    userText("task 1"), // 0
    useTool("a"), // 1
    result("a", "r"), // 2
    say("done 1"), // 3
    userText("task 2"), // 4
    useTool("b"), // 5
    result("b", "r"), // 6
    say("done 2"), // 7
  ];

  test("recent starts at a real user message", () => {
    // length 8, keepRecent 3 → start at 5 (assistant) → walk back to 4
    const { old, recent } = splitForCompaction(history, 3);
    expect(old).toEqual(history.slice(0, 4));
    expect(recent).toEqual(history.slice(4));
  });

  test("never starts recent on a tool_result", () => {
    // keepRecent 2 → start at 6 (tool_result) → walk back to 4
    expect(splitForCompaction(history, 2).recent[0]).toEqual(userText("task 2"));
  });

  test("nothing to compact", () => {
    expect(splitForCompaction(history.slice(0, 4), 2)).toEqual({ old: [], recent: history.slice(0, 4) });
  });
});

describe("TODO(4.2d) compact", () => {
  test("summarizes old turns and prepends the summary to recent[0]", async () => {
    const history = [userText("task 1"), useTool("a"), result("a", "r"), say("done 1"), userText("task 2"), useTool("b"), result("b", "r")];
    const provider = new FakeProvider([{ message: say("SUMMARY TEXT") }]);
    const out = await compact(history, { provider, model: "m", tools: [], keepRecent: 3 });
    expect(out).not.toBeNull();
    expect(out!.summary).toBe("SUMMARY TEXT");

    // the model was asked with the old part + the compaction request
    const req = provider.requests[0]!;
    expect(req.messages.slice(0, 4)).toEqual(history.slice(0, 4));
    expect(req.messages.at(-1)).toEqual(userText(COMPACTION_REQUEST));

    // new history: recent, summary merged into the first message, thinking stripped
    expect(out!.messages).toHaveLength(3);
    const first = out!.messages[0]!;
    expect(first.role).toBe("user");
    expect(first.content[0]).toEqual({ type: "text", text: "<summary>\nSUMMARY TEXT\n</summary>" });
    expect(first.content[1]).toEqual({ type: "text", text: "task 2" });
    expect(out!.messages[1]!.content.some((b) => b.type === "thinking")).toBe(false);
    expect(out!.messages[1]!.content.some((b) => b.type === "tool_use")).toBe(true);
  });

  test("returns null when there's nothing old to summarize", async () => {
    const provider = new FakeProvider([]);
    expect(await compact([userText("hi"), say("yo")], { provider, model: "m", tools: [] })).toBeNull();
  });
});
