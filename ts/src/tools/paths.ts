// ─────────────────────────────────────────────────────────────────────────────
// paths.ts — keep file tools inside the project.                     [YOU: 1.5a]
//
// The model WILL eventually try "../../etc/passwd" or an absolute path
// somewhere else — sometimes by mistake, sometimes because a file it read
// told it to (prompt injection). A path jail is the first line of defense.
// ─────────────────────────────────────────────────────────────────────────────

import { isAbsolute, relative, resolve } from "node:path";
import { ToolError } from "./tool.ts";

// TODO(1.5a): Resolve `p` against `cwd` and make sure it stays inside cwd.
// HINT: const abs = resolve(cwd, p)    (resolve handles absolute p too)
// HINT: const rel = relative(cwd, abs). It's OUTSIDE if rel starts with ".."
//       or isAbsolute(rel) (different drive on Windows). rel === "" means cwd itself: fine.
// HINT: Outside → throw new ToolError(`Path is outside the project: ${p}`)
// GOTCHA: Don't use abs.startsWith(cwd): "/proj-evil" starts with "/proj".
// LATER: symlinks can still escape. fs.realpathSync fixes that (for existing paths).
// TEST: bun test -t "1.5a"
export function resolveInCwd(cwd: string, p: string): string {
  throw new Error("TODO(1.5a): resolveInCwd");
}

