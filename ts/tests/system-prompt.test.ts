import { describe, expect, test } from "bun:test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { BASE_PROMPT, buildSystemPrompt, loadProjectInstructions } from "../src/agent/system-prompt.ts";
import { tempDir } from "./helpers.ts";

describe("TODO(1.4b) buildSystemPrompt", () => {
  const env = { cwd: "/home/me/proj", platform: "linux", date: "2026-12-09", toolNames: ["read_file", "bash"] };

  test("base prompt + env section", () => {
    const p = buildSystemPrompt(env);
    expect(p.startsWith(BASE_PROMPT.trim())).toBe(true);
    expect(p).toContain("<env>");
    expect(p).toContain("</env>");
    for (const s of ["/home/me/proj", "linux", "2026-12-09", "read_file", "bash"]) expect(p).toContain(s);
    expect(p).not.toContain("<project_instructions>");
  });

  test("project instructions are wrapped in tags, after env", () => {
    const p = buildSystemPrompt({ ...env, projectInstructions: "Use tabs." });
    expect(p).toContain("<project_instructions>");
    expect(p).toContain("Use tabs.");
    expect(p.indexOf("<env>")).toBeLessThan(p.indexOf("<project_instructions>"));
  });

  test("deterministic (prompt caching needs a stable prefix)", () => {
    expect(buildSystemPrompt(env)).toBe(buildSystemPrompt(env));
  });
});

describe("TODO(4.3) loadProjectInstructions", () => {
  test("finds files walking up, outermost first", async () => {
    const root = tempDir();
    const inner = join(root, "pkg", "app");
    mkdirSync(inner, { recursive: true });
    writeFileSync(join(root, "AGENTS.md"), "ROOT RULES");
    writeFileSync(join(inner, "CLAUDE.md"), "APP RULES");
    const out = await loadProjectInstructions(inner, root);
    expect(out).toBeDefined();
    expect(out!.indexOf("ROOT RULES")).toBeLessThan(out!.indexOf("APP RULES"));
    expect(out).toContain(join(root, "AGENTS.md"));
    expect(out).toContain(join(inner, "CLAUDE.md"));
  });

  test("does not go above stopAt", async () => {
    const root = tempDir();
    const inner = join(root, "a");
    mkdirSync(inner);
    writeFileSync(join(root, "AGENTS.md"), "OUTSIDE");
    expect(await loadProjectInstructions(inner, inner)).toBeUndefined();
  });

  test("undefined when nothing is found", async () => {
    const d = tempDir();
    expect(await loadProjectInstructions(d, d)).toBeUndefined();
  });
});
