// grep — fast code search via ripgrep (rg). Install: apt install ripgrep.   [YOU: 2.2]
//
// Why not just let the model run `grep` through bash? You can! A dedicated
// tool gives a better description, sane defaults (respects .gitignore, no
// binary files, bounded output) and can be auto-allowed as read-only.
import { resolveInCwd } from "./paths.ts";
import { truncateMiddle } from "./truncate.ts";
import { ToolError, type Tool } from "./tool.ts";

export interface GrepInput {
  /** A regular expression (ripgrep / Rust regex syntax). */
  pattern: string;
  path?: string;
  /** Only search files matching this glob, e.g. "*.ts". */
  glob?: string;
  case_insensitive?: boolean;
}

export const grepTool: Tool<GrepInput> = {
  name: "grep",
  description:
    "Search file contents with a regular expression (ripgrep syntax). Returns matching lines as " +
    "path:line:text. Respects .gitignore. Use `glob` to filter by file name, e.g. '*.py'.",
  inputSchema: {
    type: "object",
    properties: {
      pattern: { type: "string", description: "Regular expression to search for" },
      path: { type: "string", description: "File or directory to search (default: project root)" },
      glob: { type: "string", description: "Only search files whose name matches this glob" },
      case_insensitive: { type: "boolean", description: "Case-insensitive search" },
    },
    required: ["pattern"],
    additionalProperties: false,
  },
  readOnly: true,

  // TODO(2.2): Implement.
  // HINT: args = ["rg", "--line-number", "--no-heading", "--color", "never"]
  //       + ["-i"] if case_insensitive, + ["--glob", glob] if glob,
  //       + ["--", pattern, <path relative to cwd, default ".">]
  //       The "--" stops a pattern like "-foo" being read as a flag.
  // HINT: Run with Bun.spawn in ctx.cwd. ripgrep exit codes: 0 = matches,
  //       1 = no matches (return "No matches found."), 2 = error (ToolError with stderr).
  // HINT: Strip a leading "./" from each output line, and truncateMiddle to ~20000 chars.
  // GOTCHA: The pattern is passed as an argv element, never interpolated into a
  //         shell string — that's what makes this safe from injection.
  // TEST: bun test tests/tools/shell.test.ts -t "2.2"
  async execute(input, ctx) {
    throw new Error("TODO(2.2): grep");
  },
};
