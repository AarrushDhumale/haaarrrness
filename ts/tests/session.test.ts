import { describe, expect, test } from "bun:test";
import { appendFileSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { SessionStore } from "../src/session/store.ts";
import { userText, type Message } from "../src/types.ts";
import { tempDir } from "./helpers.ts";

const reply = (t: string): Message => ({ role: "assistant", content: [{ type: "text", text: t }] });

describe("TODO(4.1a) create", () => {
  test("creates <dir>/<id>.jsonl with a meta line (dir is created if missing)", async () => {
    const dir = join(tempDir(), "nested", "sessions");
    const store = new SessionStore(dir);
    const meta = await store.create({ cwd: "/proj", model: "m" });
    expect(meta.cwd).toBe("/proj");
    expect(meta.model).toBe("m");
    expect(typeof meta.id).toBe("string");
    expect(Number.isNaN(Date.parse(meta.createdAt))).toBe(false);
    const lines = readFileSync(store.path(meta.id), "utf8").trim().split("\n");
    expect(lines).toHaveLength(1);
    expect(JSON.parse(lines[0]!)).toEqual({ type: "meta", ...meta });
  });

  test("ids are unique", async () => {
    const store = new SessionStore(tempDir());
    const a = await store.create({ cwd: "/", model: "m" });
    const b = await store.create({ cwd: "/", model: "m" });
    expect(a.id).not.toBe(b.id);
  });
});

describe("TODO(4.1b) append / TODO(4.1d) load", () => {
  test("round-trips messages in order", async () => {
    const store = new SessionStore(tempDir());
    const meta = await store.create({ cwd: "/proj", model: "m" });
    const msgs = [userText("hi"), reply("hello"), userText("bye")];
    for (const m of msgs) await store.append(meta.id, m);
    const loaded = await store.load(meta.id);
    expect(loaded.meta).toEqual(meta);
    expect(loaded.messages).toEqual(msgs);
  });

  test("one JSON object per line", async () => {
    const store = new SessionStore(tempDir());
    const meta = await store.create({ cwd: "/", model: "m" });
    await store.append(meta.id, userText("line\nbreak"));
    const lines = readFileSync(store.path(meta.id), "utf8").trim().split("\n");
    expect(lines).toHaveLength(2);
    expect(JSON.parse(lines[1]!).type).toBe("message");
  });

  test("skips a corrupt (half-written) line", async () => {
    const store = new SessionStore(tempDir());
    const meta = await store.create({ cwd: "/", model: "m" });
    await store.append(meta.id, userText("ok"));
    appendFileSync(store.path(meta.id), '{"type":"message","ts":"x","message":{"ro');
    expect((await store.load(meta.id)).messages).toEqual([userText("ok")]);
  });

  test("a file without a meta line is invalid", async () => {
    const dir = tempDir();
    appendFileSync(join(dir, "bad.jsonl"), JSON.stringify({ type: "message", ts: "x", message: userText("x") }) + "\n");
    await expect(new SessionStore(dir).load("bad")).rejects.toThrow("Invalid session file");
  });
});

describe("TODO(4.1c) appendCompaction", () => {
  test("a compaction entry replaces everything before it", async () => {
    const store = new SessionStore(tempDir());
    const meta = await store.create({ cwd: "/", model: "m" });
    await store.append(meta.id, userText("old 1"));
    await store.append(meta.id, reply("old 2"));
    const compacted = [userText("<summary>\nstuff\n</summary>")];
    await store.appendCompaction(meta.id, "stuff", compacted);
    await store.append(meta.id, reply("new"));
    expect((await store.load(meta.id)).messages).toEqual([...compacted, reply("new")]);
  });
});

describe("TODO(4.1e) list", () => {
  test("newest first; missing dir → []", async () => {
    expect(await new SessionStore(join(tempDir(), "nope")).list()).toEqual([]);
    const store = new SessionStore(tempDir());
    const a = await store.create({ cwd: "/a", model: "m" });
    await Bun.sleep(5);
    const b = await store.create({ cwd: "/b", model: "m" });
    const list = await store.list();
    expect(list.map((s) => s.id)).toEqual([b.id, a.id]);
    expect(list[0]).toEqual(b);
  });
});
