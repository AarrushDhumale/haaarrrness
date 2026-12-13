// list_files — let the model discover the project layout.          [YOU: 1.5c]
import { resolveInCwd } from "./paths.ts";
import type { Tool } from "./tool.ts";

export interface ListFilesInput {
  /** Directory to search in, relative to the project root. Default ".". */
  path?: string;
  /** Glob pattern, e.g. "**\/*.ts". Default "**\/*". */
  pattern?: string;
}

export const LIST_LIMIT = 500;
export const IGNORED_DIRS = ["node_modules", ".git", "dist", "build", ".next", ".venv", "__pycache__"];

export const listFilesTool: Tool<ListFilesInput> = {
  name: "list_files",
  description:
    "List files in the project matching a glob pattern (default: all files). " +
    "Returns paths relative to the searched directory, sorted. Ignores node_modules, .git and build output.",
  inputSchema: {
    type: "object",
    properties: {
      path: { type: "string", description: "Directory to list, relative to the project root (default '.')" },
      pattern: { type: "string", description: "Glob pattern, e.g. '**/*.ts' or 'src/*' (default '**/*')" },
    },
    additionalProperties: false,
  },
  readOnly: true,

  // TODO(1.5c): Implement.
  // HINT: dir = resolveInCwd(ctx.cwd, input.path ?? ".")
  // HINT: Bun has a built-in glob: `new Bun.Glob(pattern).scan({ cwd: dir, onlyFiles: true, dot: true })`
  //       It's an async iterator of relative paths.
  // HINT: Skip any path that has an IGNORED_DIRS entry as one of its segments
  //       (split on "/" and check).
  // HINT: Sort. If more than LIST_LIMIT, keep the first LIST_LIMIT and append
  //       `... (${n} more files not shown)`. If none: "No files found."
  // HINT: One path per line.
  // LATER: respect .gitignore (hint: `git ls-files` or ripgrep's `rg --files` do it for you).
  // TEST: bun test tests/tools/files.test.ts -t "1.5c"
  async execute(input, ctx) {
    throw new Error("TODO(1.5c): list_files");
  },
};
