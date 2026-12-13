// ─────────────────────────────────────────────────────────────────────────────
// tool.ts — the Tool contract and a registry.                   [GIVEN, complete]
//
// A tool is: a name + a description (that's the model's ONLY documentation —
// write it like a docstring for a smart junior dev) + a JSON schema for input
// + an execute() that returns a string.
//
// Conventions used across this harness:
//   - execute() returns plain text. That text becomes the tool_result.
//   - For "expected" failures (file not found, ambiguous edit, ...) THROW a
//     ToolError with a helpful message. The loop turns it into a tool_result
//     with is_error: true, so the model can read it and self-correct.
//   - Any other thrown error is treated the same way, but it signals a bug.
//
// READ: anthropic.com/engineering/writing-tools-for-agents
// ─────────────────────────────────────────────────────────────────────────────

import type { JSONSchema } from "../types.ts";
import type { ToolSpec } from "../providers/provider.ts";

export interface ToolContext {
  /** The project root. Tools must not touch files outside it (see paths.ts). */
  cwd: string;
  signal?: AbortSignal;
  /**
   * Absolute paths the agent has read (or written) this session. Used by
   * write_file / edit_file to enforce "read before you overwrite".
   */
  readFiles: Set<string>;
}

export interface Tool<I = any> {
  name: string;
  description: string;
  inputSchema: JSONSchema;
  /** true for tools with no side effects; permissions auto-allow these. */
  readOnly?: boolean;
  execute(input: I, ctx: ToolContext): Promise<string>;
}

/** Throw this for errors the MODEL should see and react to. */
export class ToolError extends Error {
  override name = "ToolError";
}

export class ToolRegistry {
  private tools = new Map<string, Tool>();

  constructor(tools: Tool[] = []) {
    for (const t of tools) this.register(t);
  }

  register(tool: Tool): void {
    if (this.tools.has(tool.name)) throw new Error(`Duplicate tool: ${tool.name}`);
    this.tools.set(tool.name, tool);
  }

  get(name: string): Tool | undefined {
    return this.tools.get(name);
  }

  list(): Tool[] {
    return [...this.tools.values()];
  }

  /** Tool definitions in the shape providers expect. Order is stable (helps prompt caching). */
  specs(): ToolSpec[] {
    return this.list().map((t) => ({
      name: t.name,
      description: t.description,
      inputSchema: t.inputSchema,
    }));
  }
}

export function newToolContext(cwd: string, signal?: AbortSignal): ToolContext {
  return { cwd, signal, readFiles: new Set() };
}
