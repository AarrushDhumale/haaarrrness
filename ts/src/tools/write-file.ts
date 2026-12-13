// write_file — create or overwrite a whole file.                    [YOU: 2.1a]
import { existsSync, mkdirSync } from "node:fs";
import { dirname, relative } from "node:path";
import { resolveInCwd } from "./paths.ts";
import { ToolError, type Tool } from "./tool.ts";

export interface WriteFileInput {
  path: string;
  content: string;
}

export const writeFileTool: Tool<WriteFileInput> = {
  name: "write_file",
  description:
    "Create a new file, or completely overwrite an existing one, with the given content. " +
    "Creates parent directories as needed. To change part of an existing file, prefer edit_file. " +
    "You must read an existing file with read_file before overwriting it.",
  inputSchema: {
    type: "object",
    properties: {
      path: { type: "string", description: "File path, relative to the project root" },
      content: { type: "string", description: "The full new content of the file" },
    },
    required: ["path", "content"],
    additionalProperties: false,
  },

  // TODO(2.1a): Implement.
  // HINT: abs = resolveInCwd(...)
  // HINT: If the file EXISTS and !ctx.readFiles.has(abs) → ToolError telling the
  //       model to read it first. WHY: stops the model clobbering a file it has
  //       never seen (e.g. one the user just changed). Claude Code does the same.
  // HINT: mkdirSync(dirname(abs), { recursive: true }); await Bun.write(abs, content)
  // HINT: Add abs to ctx.readFiles (the model now knows its content).
  // HINT: Return `Wrote ${bytes} bytes to ${relativePath}` — confirmations help the model.
  // TEST: bun test -t "2.1a"
  async execute(input, ctx) {
    throw new Error("TODO(2.1a): write_file");
  },
};
