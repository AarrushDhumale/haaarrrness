// read_file — the most-used tool in any coding agent.              [YOU: 1.5b]
import { existsSync, statSync } from "node:fs";
import { resolveInCwd } from "./paths.ts";
import { ToolError, type Tool } from "./tool.ts";

export interface ReadFileInput {
  path: string;
  /** 1-based line to start from. Default 1. */
  offset?: number;
  /** Max lines to return. Default 2000. */
  limit?: number;
}

export const DEFAULT_READ_LIMIT = 2000;

export const readFileTool: Tool<ReadFileInput> = {
  name: "read_file",
  // The description is the model's ONLY documentation. Tweak it and watch behavior change.
  description:
    "Read a text file from the project. Returns lines prefixed with their 1-based line numbers. " +
    `Use offset/limit to page through large files (default limit ${DEFAULT_READ_LIMIT} lines). ` +
    "Always read a file before editing it.",
  inputSchema: {
    type: "object",
    properties: {
      path: { type: "string", description: "File path, relative to the project root" },
      offset: { type: "integer", description: "1-based line number to start at" },
      limit: { type: "integer", description: "Maximum number of lines to return" },
    },
    required: ["path"],
    additionalProperties: false,
  },
  readOnly: true,

  // TODO(1.5b): Implement.
  // HINT: abs = resolveInCwd(ctx.cwd, input.path)
  // HINT: Not found → ToolError(`File not found: ${input.path}`). A directory →
  //       ToolError telling the model to use list_files instead.
  // HINT: Read with `await Bun.file(abs).text()`, split on "\n".
  // HINT: Format each line like `cat -n`: String(lineNo).padStart(6) + "\t" + line
  // HINT: Apply offset/limit. If more lines remain after the window, append
  //       `\n... (${remaining} more lines; use offset=${next} to continue)`.
  // HINT: Empty file → return "(empty file)".
  // HINT: Record the read: ctx.readFiles.add(abs). write/edit (2.1) check this.
  // WHY line numbers? The model uses them to talk about code precisely, and
  //     they make "which occurrence?" ambiguities rarer when editing.
  // TEST: bun test tests/tools/files.test.ts -t "1.5b"
  async execute(input, ctx) {
    throw new Error("TODO(1.5b): read_file");
  },
};

