import { describe, expect, test } from "bun:test";
import { evaluate, matchPattern, PermissionChecker, subjectOf, type PermissionRule } from "../src/permissions.ts";
import type { ToolUseBlock } from "../src/types.ts";

const call = (name: string, input: Record<string, unknown> = {}): ToolUseBlock => ({
  type: "tool_use",
  id: "t",
  name,
  input,
});
const bash = (command: string) => call("bash", { command });

describe("TODO(2.4a) subjectOf", () => {
  test("picks the right field per tool", () => {
    expect(subjectOf(bash("ls -la"))).toBe("ls -la");
    expect(subjectOf(call("read_file", { path: "a.ts" }))).toBe("a.ts");
    expect(subjectOf(call("write_file", { path: "b.ts", content: "x" }))).toBe("b.ts");
    expect(subjectOf(call("edit_file", { path: "c.ts" }))).toBe("c.ts");
    expect(subjectOf(call("list_files", { path: "src" }))).toBe("src");
    expect(subjectOf(call("grep", { pattern: "TODO" }))).toBe("TODO");
    expect(subjectOf(call("mystery", { x: 1 }))).toBe("");
    expect(subjectOf(call("list_files"))).toBe("");
  });
});

describe("TODO(2.4b) matchPattern", () => {
  test("literal and wildcard", () => {
    expect(matchPattern("git status", "git status")).toBe(true);
    expect(matchPattern("git *", "git status")).toBe(true);
    expect(matchPattern("git *", "git")).toBe(false);
    expect(matchPattern("*", "")).toBe(true);
    expect(matchPattern("src/*.ts", "src/a.ts")).toBe(true);
    expect(matchPattern("*.env*", "config/.env.local")).toBe(true);
  });

  test("whole-string match", () => {
    expect(matchPattern("git *", "sudo git push")).toBe(false);
    expect(matchPattern("ls", "ls; rm -rf /")).toBe(false);
  });

  test("regex specials are literal", () => {
    expect(matchPattern("a.b", "axb")).toBe(false);
    expect(matchPattern("(x)+", "(x)+")).toBe(true);
    expect(matchPattern("$HOME", "$HOME")).toBe(true);
  });

  test("* crosses newlines", () => {
    expect(matchPattern("echo *", "echo a\nb")).toBe(true);
  });
});

describe("TODO(2.4c) evaluate", () => {
  test("defaults: read-only tools allowed, others ask", () => {
    expect(evaluate([], call("read_file", { path: "a" }))).toBe("allow");
    expect(evaluate([], call("grep", { pattern: "a" }))).toBe("allow");
    expect(evaluate([], call("list_files"))).toBe("allow");
    expect(evaluate([], bash("ls"))).toBe("ask");
    expect(evaluate([], call("write_file", { path: "a" }))).toBe("ask");
  });

  test("rules match by tool and pattern", () => {
    const rules: PermissionRule[] = [{ tool: "bash", pattern: "git *", decision: "allow" }];
    expect(evaluate(rules, bash("git status"))).toBe("allow");
    expect(evaluate(rules, bash("rm -rf /"))).toBe("ask");
  });

  test("a rule without pattern matches every call of that tool; '*' matches every tool", () => {
    expect(evaluate([{ tool: "write_file", decision: "allow" }], call("write_file", { path: "x" }))).toBe("allow");
    expect(evaluate([{ tool: "*", decision: "deny" }], call("read_file", { path: "x" }))).toBe("deny");
  });

  test("deny beats allow beats ask", () => {
    const rules: PermissionRule[] = [
      { tool: "bash", decision: "ask" },
      { tool: "bash", pattern: "git *", decision: "allow" },
      { tool: "bash", pattern: "git push*", decision: "deny" },
    ];
    expect(evaluate(rules, bash("git push origin main"))).toBe("deny");
    expect(evaluate(rules, bash("git log"))).toBe("allow");
    expect(evaluate(rules, bash("make"))).toBe("ask");
  });

  test("rules can force read-only tools to ask", () => {
    expect(evaluate([{ tool: "read_file", pattern: "*.env", decision: "ask" }], call("read_file", { path: ".env" }))).toBe("ask");
  });
});

describe("TODO(2.4d) PermissionChecker", () => {
  test("allow/deny without prompting", async () => {
    let asked = 0;
    const pc = new PermissionChecker([{ tool: "bash", pattern: "rm *", decision: "deny" }], async () => {
      asked++;
      return "once";
    });
    expect(await pc.check(call("read_file", { path: "a" }))).toBe(true);
    expect(await pc.check(bash("rm -rf x"))).toBe(false);
    expect(asked).toBe(0);
  });

  test("ask → once / deny", async () => {
    let answer: "once" | "deny" = "once";
    const pc = new PermissionChecker([], async () => answer);
    expect(await pc.check(bash("make"))).toBe(true);
    answer = "deny";
    expect(await pc.check(bash("make"))).toBe(false);
  });

  test("'always' adds an allow rule for that exact subject", async () => {
    let asked = 0;
    const pc = new PermissionChecker([], async () => {
      asked++;
      return "always";
    });
    expect(await pc.check(bash("npm test"))).toBe(true);
    expect(await pc.check(bash("npm test"))).toBe(true);
    expect(asked).toBe(1);
    expect(pc.rules).toContainEqual({ tool: "bash", pattern: "npm test", decision: "allow" });
  });

  test("no prompt function (headless) → ask means no", async () => {
    const pc = new PermissionChecker();
    expect(await pc.check(bash("make"))).toBe(false);
    expect(await pc.check(call("grep", { pattern: "x" }))).toBe(true);
  });
});
