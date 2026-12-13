// edit_file — targeted string replacement. The tool that matters most for
// coding quality: how you let the model edit decides how often edits fail.   [YOU: 2.1b]
//
// READ: aider.chat/docs/more/edit-formats.html  (whole / diff / udiff — trade-offs)
//       Codex's apply_patch format (openai/codex: search "apply_patch")
//       opencode's edit tool (packages/opencode/src/tool/edit.ts) — it has a
//       cascade of fuzzy matchers for when the exact match fails. Worth a look later.
import { existsSync } from "node:fs";
import { relative } from "node:path";
import { resolveInCwd } from "./paths.ts";
import { ToolError, type Tool } from "./tool.ts";

export interface EditFileInput {
  path: string;
  old_string: string;
  new_string: string;
  /** Replace every occurrence instead of requiring exactly one. */
  replace_all?: boolean;
}

export const editFileTool: Tool<EditFileInput> = {
  name: "edit_file",
  description:
    "Edit a file by replacing an exact string. old_string must match the file exactly, including " +
    "whitespace and indentation, and must be unique in the file unless replace_all is true " +
    "(include surrounding lines to make it unique). Read the file first. Do not include the " +
    "line-number prefixes from read_file output in old_string.",
  inputSchema: {
    type: "object",
    properties: {
      path: { type: "string", description: "File path, relative to the project root" },
      old_string: { type: "string", description: "Exact text to replace" },
      new_string: { type: "string", description: "Replacement text" },
      replace_all: { type: "boolean", description: "Replace all occurrences (default false)" },
    },
    required: ["path", "old_string", "new_string"],
    additionalProperties: false,
  },

  // TODO(2.1b): Implement. Each failure below is a ToolError with a message
  //             that tells the model HOW TO FIX its call:
  // HINT: file missing                 → "File not found … (use write_file to create it)"
  // HINT: not in ctx.readFiles         → "read it first"
  // HINT: old_string === new_string    → "no change"
  // HINT: old_string === ""            → "old_string must not be empty"
  // HINT: count occurrences (content.split(old_string).length - 1)
  //         0                          → "old_string not found" (+ suggest re-reading the file)
  //         >1 and !replace_all        → `found ${n} times; add context or set replace_all`
  // HINT: Replace with content.split(old).join(new) — NOT String.replace, whose
  //       replacement string treats "$&", "$1" etc. specially. (Real bug in real harnesses!)
  // HINT: Return `Edited ${rel} (${n} replacement${n === 1 ? "" : "s"})`.
  // LATER: return a small unified diff so the UI can render it.
  // TEST: bun test -t "2.1b"
  async execute(input, ctx) {
    throw new Error("TODO(2.1b): edit_file");
  },
};
