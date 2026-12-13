import { describe, expect, test } from "bun:test";
import { join } from "node:path";
import { resolveInCwd } from "../../src/tools/paths.ts";
import { truncateMiddle } from "../../src/tools/truncate.ts";
import { ToolError } from "../../src/tools/tool.ts";

describe("TODO(1.5a) resolveInCwd", () => {
  const cwd = "/home/me/proj";

  test("resolves relative paths", () => {
    expect(resolveInCwd(cwd, "src/a.ts")).toBe(join(cwd, "src/a.ts"));
    expect(resolveInCwd(cwd, "./src/../b.ts")).toBe(join(cwd, "b.ts"));
    expect(resolveInCwd(cwd, ".")).toBe(cwd);
  });

  test("allows absolute paths inside the project", () => {
    expect(resolveInCwd(cwd, "/home/me/proj/x")).toBe("/home/me/proj/x");
  });

  test("rejects escapes with a ToolError", () => {
    for (const p of ["..", "../other", "src/../../x", "/etc/passwd", "/home/me/proj-evil/x"]) {
      expect(() => resolveInCwd(cwd, p)).toThrow(ToolError);
    }
    expect(() => resolveInCwd(cwd, "/etc/passwd")).toThrow("Path is outside the project: /etc/passwd");
  });

  test("a file literally named '..foo' is fine", () => {
    expect(resolveInCwd(cwd, "..foo")).toBe(join(cwd, "..foo"));
  });
});

describe("TODO(2.3a) truncateMiddle", () => {
  test("short strings are unchanged", () => {
    expect(truncateMiddle("hello", 10)).toBe("hello");
    expect(truncateMiddle("0123456789", 10)).toBe("0123456789");
  });

  test("keeps head and tail with a marker", () => {
    const s = "a".repeat(50) + "b".repeat(50);
    const out = truncateMiddle(s, 10);
    expect(out).toBe("aaaaa\n\n... [90 characters truncated] ...\n\nbbbbb");
  });

  test("odd max: head floor, tail ceil", () => {
    const out = truncateMiddle("0123456789ABCDEF", 5);
    expect(out).toBe("01\n\n... [11 characters truncated] ...\n\nDEF");
  });
});
