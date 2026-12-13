// bash — the one tool that can do everything. mini-swe-agent uses ONLY this
// tool and still scores well on SWE-bench.                       [YOU: 1.5d, 2.3b]
//
// SAFETY: this runs real commands on your machine. Permissions (2.4) gate it;
// a sandbox (Docker, bubblewrap on Linux, sandbox-exec on macOS) is the real fix.
// READ: Codex's sandboxing docs (openai/codex, docs/sandbox.md); look at how
//       it uses Landlock/seccomp on Linux.
import { truncateMiddle } from "./truncate.ts";
import type { Tool } from "./tool.ts";

export interface BashInput {
  command: string;
  /** Default 120000 (2 min). */
  timeout_ms?: number;
}

export const DEFAULT_TIMEOUT_MS = 120_000;
export const MAX_OUTPUT_CHARS = 30_000;

export const bashTool: Tool<BashInput> = {
  name: "bash",
  description:
    "Run a shell command in the project root with bash and return its combined stdout/stderr " +
    "and exit code. Each call runs in a fresh shell (cd and env vars do not persist between calls). " +
    "Avoid interactive commands; they will hang until the timeout. Long output is truncated in the middle.",
  inputSchema: {
    type: "object",
    properties: {
      command: { type: "string", description: "The command to run" },
      timeout_ms: { type: "integer", description: `Timeout in milliseconds (default ${DEFAULT_TIMEOUT_MS})` },
    },
    required: ["command"],
    additionalProperties: false,
  },

  // TODO(1.5d): Implement.
  // HINT: const proc = Bun.spawn(["bash", "-c", input.command], {
  //         cwd: ctx.cwd, stdout: "pipe", stderr: "pipe", stdin: "ignore" })
  // HINT: Read both streams concurrently: await Promise.all([new Response(proc.stdout).text(),
  //       new Response(proc.stderr).text(), proc.exited])
  // HINT: Output = stdout, then stderr (if any). Empty → "(no output)".
  //       Non-zero exit → append `\n[exit code ${code}]`.
  // GOTCHA: A non-zero exit code is NOT a tool error. Return normally — the
  //         model needs to see the failing test output to fix it.
  //
  // TODO(2.3b): Safety.
  // HINT: Timeout: setTimeout(() => proc.kill(), timeout); clearTimeout when done.
  //       If it fired, append `\n[timed out after ${ms}ms]`.
  // HINT: Abort: if ctx.signal fires, kill the process too
  //       (ctx.signal?.addEventListener("abort", ...)).
  // HINT: Truncate: return truncateMiddle(output, MAX_OUTPUT_CHARS).
  // LATER: kill the whole process GROUP (commands spawn children), stream output to the UI.
  // TEST: bun test tests/tools/shell.test.ts
  async execute(input, ctx) {
    throw new Error("TODO(1.5d): bash");
  },
};
