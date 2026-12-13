import { beforeEach, describe, expect, test } from "bun:test";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { readFileTool } from "../../src/tools/read-file.ts";
import { LIST_LIMIT, listFilesTool } from "../../src/tools/list-files.ts";
import { writeFileTool } from "../../src/tools/write-file.ts";
import { editFileTool } from "../../src/tools/edit-file.ts";
import { newToolContext, ToolError, type ToolContext } from "../../src/tools/tool.ts";
import { tempDir } from "../helpers.ts";

let dir: string;
let ctx: ToolContext;

beforeEach(() => {
  dir = tempDir();
  ctx = newToolContext(dir);
});

const put = (rel: string, content: string) => {
  mkdirSync(join(dir, rel, ".."), { recursive: true });
  writeFileSync(join(dir, rel), content);
};

describe("TODO(1.5b) read_file", () => {
  test("numbers lines like cat -n", async () => {
    put("a.txt", "one\ntwo\nthree");
    expect(await readFileTool.execute({ path: "a.txt" }, ctx)).toBe(
      "     1\tone\n     2\ttwo\n     3\tthree",
    );
  });

  test("offset and limit, with a continuation hint", async () => {
    put("a.txt", ["l1", "l2", "l3", "l4", "l5"].join("\n"));
    const out = await readFileTool.execute({ path: "a.txt", offset: 2, limit: 2 }, ctx);
    expect(out).toBe("     2\tl2\n     3\tl3\n... (2 more lines; use offset=4 to continue)");
  });

  test("records the read in ctx.readFiles", async () => {
    put("a.txt", "x");
    await readFileTool.execute({ path: "a.txt" }, ctx);
    expect(ctx.readFiles.has(join(dir, "a.txt"))).toBe(true);
  });

  test("empty file", async () => {
    put("e.txt", "");
    expect(await readFileTool.execute({ path: "e.txt" }, ctx)).toBe("(empty file)");
  });

  test("missing file / directory / outside → ToolError", async () => {
    mkdirSync(join(dir, "sub"));
    await expect(readFileTool.execute({ path: "nope.txt" }, ctx)).rejects.toThrow("File not found: nope.txt");
    await expect(readFileTool.execute({ path: "sub" }, ctx)).rejects.toThrow(ToolError);
    await expect(readFileTool.execute({ path: "../x" }, ctx)).rejects.toThrow(ToolError);
  });
});

describe("TODO(1.5c) list_files", () => {
  test("lists recursively, sorted, ignoring junk dirs", async () => {
    put("b.ts", "");
    put("a.md", "");
    put("src/c.ts", "");
    put(".env.example", "");
    put("node_modules/pkg/index.js", "");
    put(".git/HEAD", "");
    expect(await listFilesTool.execute({}, ctx)).toBe([".env.example", "a.md", "b.ts", "src/c.ts"].join("\n"));
  });

  test("pattern and path", async () => {
    put("src/a.ts", "");
    put("src/b.js", "");
    put("src/deep/c.ts", "");
    expect(await listFilesTool.execute({ pattern: "**/*.ts" }, ctx)).toBe("src/a.ts\nsrc/deep/c.ts");
    expect(await listFilesTool.execute({ path: "src/deep" }, ctx)).toBe("c.ts");
  });

  test("no matches", async () => {
    expect(await listFilesTool.execute({}, ctx)).toBe("No files found.");
  });

  test("caps output at LIST_LIMIT", async () => {
    for (let i = 0; i < LIST_LIMIT + 7; i++) put(`f${String(i).padStart(4, "0")}.txt`, "");
    const out = await listFilesTool.execute({}, ctx);
    const lines = out.split("\n");
    expect(lines).toHaveLength(LIST_LIMIT + 1);
    expect(lines.at(-1)).toBe("... (7 more files not shown)");
  });
});

describe("TODO(2.1a) write_file", () => {
  test("creates new files and parent dirs", async () => {
    const out = await writeFileTool.execute({ path: "deep/new/x.txt", content: "héllo" }, ctx);
    expect(readFileSync(join(dir, "deep/new/x.txt"), "utf8")).toBe("héllo");
    expect(out).toBe("Wrote 6 bytes to deep/new/x.txt");
    expect(ctx.readFiles.has(join(dir, "deep/new/x.txt"))).toBe(true);
  });

  test("refuses to overwrite an existing file that wasn't read", async () => {
    put("x.txt", "original");
    await expect(writeFileTool.execute({ path: "x.txt", content: "new" }, ctx)).rejects.toThrow(ToolError);
    expect(readFileSync(join(dir, "x.txt"), "utf8")).toBe("original");
  });

  test("overwrites after reading", async () => {
    put("x.txt", "original");
    await readFileTool.execute({ path: "x.txt" }, ctx);
    await writeFileTool.execute({ path: "x.txt", content: "new" }, ctx);
    expect(readFileSync(join(dir, "x.txt"), "utf8")).toBe("new");
  });

  test("path jail", async () => {
    await expect(writeFileTool.execute({ path: "../escape.txt", content: "x" }, ctx)).rejects.toThrow(ToolError);
  });
});

describe("TODO(2.1b) edit_file", () => {
  async function readIt(rel: string) {
    await readFileTool.execute({ path: rel }, ctx);
  }

  test("replaces a unique string", async () => {
    put("a.ts", "const x = 1;\nconst y = 2;\n");
    await readIt("a.ts");
    const out = await editFileTool.execute({ path: "a.ts", old_string: "x = 1", new_string: "x = 42" }, ctx);
    expect(out).toBe("Edited a.ts (1 replacement)");
    expect(readFileSync(join(dir, "a.ts"), "utf8")).toBe("const x = 42;\nconst y = 2;\n");
  });

  test("must read first", async () => {
    put("a.ts", "abc");
    await expect(editFileTool.execute({ path: "a.ts", old_string: "a", new_string: "b" }, ctx)).rejects.toThrow(
      /read/i,
    );
  });

  test("errors: missing file, not found, ambiguous, no-op, empty", async () => {
    put("a.ts", "foo foo bar");
    await readIt("a.ts");
    const e = (input: Record<string, unknown>) =>
      editFileTool.execute({ path: "a.ts", old_string: "x", new_string: "y", ...input } as never, ctx);
    await expect(e({ path: "missing.ts" })).rejects.toThrow(ToolError);
    await expect(e({ old_string: "zzz" })).rejects.toThrow(/not found/);
    await expect(e({ old_string: "foo" })).rejects.toThrow(/2 times/);
    await expect(e({ old_string: "bar", new_string: "bar" })).rejects.toThrow(ToolError);
    await expect(e({ old_string: "" })).rejects.toThrow(ToolError);
    expect(readFileSync(join(dir, "a.ts"), "utf8")).toBe("foo foo bar");
  });

  test("replace_all", async () => {
    put("a.ts", "foo foo bar foo");
    await readIt("a.ts");
    const out = await editFileTool.execute(
      { path: "a.ts", old_string: "foo", new_string: "baz", replace_all: true },
      ctx,
    );
    expect(out).toBe("Edited a.ts (3 replacements)");
    expect(readFileSync(join(dir, "a.ts"), "utf8")).toBe("baz baz bar baz");
  });

  test("'$&' in new_string is inserted literally", async () => {
    put("a.ts", "price = X");
    await readIt("a.ts");
    await editFileTool.execute({ path: "a.ts", old_string: "X", new_string: "$& and $1" }, ctx);
    expect(readFileSync(join(dir, "a.ts"), "utf8")).toBe("price = $& and $1");
  });
});
