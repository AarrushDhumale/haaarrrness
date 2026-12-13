// ─────────────────────────────────────────────────────────────────────────────
// store.ts — persist conversations as JSONL so they can be resumed.   [YOU: 4.1]
//
// One file per session: <dir>/<id>.jsonl, one JSON object per line.
// Append-only JSONL is the format pi, Claude Code and Codex all use:
//   - crash-safe (a half-written last line loses one entry, not the file)
//   - cheap to append (no rewrite of the whole history every turn)
//   - easy to grep / replay / turn into eval data later
//
// File layout:
//   {"type":"meta","id":"…","createdAt":"…","cwd":"…","model":"…"}     ← line 1
//   {"type":"message","ts":"…","message":{…}}
//   {"type":"compaction","ts":"…","summary":"…","keep":6}             ← after compaction
//   {"type":"message", …}
//
// COMPARE: pi-mono packages/coding-agent — its session format supports BRANCHING
//          (each entry has a parent id), which enables "go back and try again".
// ─────────────────────────────────────────────────────────────────────────────

import { appendFile, mkdir, readdir } from "node:fs/promises";
import { join } from "node:path";
import type { Message } from "../types.ts";

export interface SessionMeta {
  id: string;
  createdAt: string;
  cwd: string;
  model: string;
}

export type SessionEntry =
  | ({ type: "meta" } & SessionMeta)
  | { type: "message"; ts: string; message: Message }
  /** `messages` is the full post-compaction history at the time of compaction. */
  | { type: "compaction"; ts: string; summary: string; messages: Message[] };

export class SessionStore {
  constructor(private dir: string) {}

  path(id: string): string {
    return join(this.dir, `${id}.jsonl`);
  }

  // TODO(4.1a): Create a session file with its meta line; return the meta.
  // HINT: await mkdir(this.dir, { recursive: true })
  // HINT: id: something sortable + unique, e.g. new Date().toISOString().replace(/[:.]/g, "-")
  //       + "-" + crypto.randomUUID().slice(0, 8)
  // HINT: Write the first line with appendFile(path, JSON.stringify(entry) + "\n").
  async create(init: { cwd: string; model: string }): Promise<SessionMeta> {
    throw new Error("TODO(4.1a): SessionStore.create");
  }

  // TODO(4.1b): Append one message entry.
  async append(id: string, message: Message): Promise<void> {
    throw new Error("TODO(4.1b): SessionStore.append");
  }

  // TODO(4.1c): Record a compaction: store the new (shortened) history.
  async appendCompaction(id: string, summary: string, messages: Message[]): Promise<void> {
    throw new Error("TODO(4.1c): SessionStore.appendCompaction");
  }

  // TODO(4.1d): Rebuild the session.
  // HINT: Read the file (Bun.file(path).text()), split on "\n", skip empty lines.
  // HINT: JSON.parse each line inside try/catch — skip a corrupt line (e.g. a
  //       truncated last line after a crash) instead of failing the whole load.
  // HINT: "meta" → meta; "message" → messages.push; "compaction" → messages =
  //       [...entry.messages] (REPLACES everything before it).
  // HINT: No meta line → throw new Error("Invalid session file").
  async load(id: string): Promise<{ meta: SessionMeta; messages: Message[] }> {
    throw new Error("TODO(4.1d): SessionStore.load");
  }

  // TODO(4.1e): List sessions, newest first.
  // HINT: readdir(this.dir) (return [] if the dir doesn't exist), keep *.jsonl,
  //       read the FIRST line of each for the meta, sort by createdAt descending.
  // TEST: bun test tests/session.test.ts
  async list(): Promise<SessionMeta[]> {
    throw new Error("TODO(4.1e): SessionStore.list");
  }
}

