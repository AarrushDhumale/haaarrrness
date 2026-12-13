import { beforeEach, describe, expect, test } from "bun:test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { bashTool, MAX_OUTPUT_CHARS } from "../../src/tools/bash.ts";
import { grepTool } from "../../src/tools/grep.ts";
import { newToolContext, type ToolContext } from "../../src/tools/tool.ts";
import { tempDir } from "../helpers.ts";

let dir: string;
let ctx: ToolContext;

beforeEach(() => {
  dir = tempDir();
  ctx = newToolContext(dir);
});

describe("TODO(1.5d) bash", () => {
  test("returns stdout", async () => {
    expect(await bashTool.execute({ command: "echo hello" }, ctx)).toBe("hello\n");
  });

  test("runs in ctx.cwd", async () => {
    expect((await bashTool.execute({ command: "pwd" }, ctx)).trim()).toBe(dir);
  });

  test("includes stderr after stdout", async () => {
    const out = await bashTool.execute({ command: "echo out; echo err >&2" }, ctx);
    expect(out.indexOf("out")).toBeLessThan(out.indexOf("err"));
  });

  test("non-zero exit is reported, not thrown", async () => {
    const out = await bashTool.execute({ command: "echo failing; exit 3" }, ctx);
    expect(out).toContain("failing");
    expect(out).toContain("[exit code 3]");
  });

  test("no output", async () => {
    expect(await bashTool.execute({ command: "true" }, ctx)).toBe("(no output)");
  });
});

describe("TODO(2.3b) bash safety", () => {
  test("timeout kills the command", async () => {
    const t0 = Date.now();
    const out = await bashTool.execute({ command: "sleep 10", timeout_ms: 200 }, ctx);
    expect(Date.now() - t0).toBeLessThan(3000);
    expect(out).toContain("[timed out after 200ms]");
  });

  test("abort signal kills the command", async () => {
    const ac = new AbortController();
    const c = newToolContext(dir, ac.signal);
    setTimeout(() => ac.abort(), 100);
    const t0 = Date.now();
    const out = await bashTool.execute({ command: "sleep 10" }, c);
    const elapsed = Date.now() - t0;
    expect(typeof out).toBe("string"); // resolves with whatever output there was; doesn't throw
    expect(elapsed).toBeGreaterThanOrEqual(80); // it really ran until the abort
    expect(elapsed).toBeLessThan(3000); // ...and the abort really killed it
  });

  test("huge output is truncated", async () => {
    const out = await bashTool.execute({ command: "head -c 200000 /dev/zero | tr '\\0' 'x'" }, ctx);
    expect(out.length).toBeLessThan(MAX_OUTPUT_CHARS + 100);
    expect(out).toContain("characters truncated");
  });
});

const hasRg = Bun.which("rg") !== null;

describe.skipIf(!hasRg)("TODO(2.2) grep", () => {
  beforeEach(() => {
    mkdirSync(join(dir, "src"));
    writeFileSync(join(dir, "src/a.ts"), "const Foo = 1;\nconst bar = 2;\n");
    writeFileSync(join(dir, "src/b.py"), "foo = 3\n");
  });

  test("finds matches as path:line:text", async () => {
    const out = await grepTool.execute({ pattern: "Foo" }, ctx);
    expect(out.trim()).toBe("src/a.ts:1:const Foo = 1;");
  });

  test("case_insensitive and glob", async () => {
    const all = await grepTool.execute({ pattern: "foo", case_insensitive: true }, ctx);
    expect(all.trim().split("\n").sort()).toEqual(["src/a.ts:1:const Foo = 1;", "src/b.py:1:foo = 3"]);
    const py = await grepTool.execute({ pattern: "foo", case_insensitive: true, glob: "*.py" }, ctx);
    expect(py.trim()).toBe("src/b.py:1:foo = 3");
  });

  test("no matches", async () => {
    expect(await grepTool.execute({ pattern: "nothing_here" }, ctx)).toBe("No matches found.");
  });

  test("a pattern starting with '-' is not treated as a flag", async () => {
    writeFileSync(join(dir, "c.txt"), "x --version y\n");
    expect(await grepTool.execute({ pattern: "--version" }, ctx)).toContain("c.txt:1:");
  });

  test("invalid regex → error", async () => {
    await expect(grepTool.execute({ pattern: "(unclosed" }, ctx)).rejects.toThrow();
  });
});
