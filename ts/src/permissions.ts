// ─────────────────────────────────────────────────────────────────────────────
// permissions.ts — decide which tool calls run without asking.      [YOU: 2.4]
//
// Every harness has this: Claude Code's allow/ask/deny rules, opencode's
// `permission` config, Codex's approval modes. The model proposes, the
// human (or a policy) disposes.
//
// Our model:
//   rule = { tool: "bash" | "*", pattern?: "git *", decision: "allow" | "ask" | "deny" }
//   The "subject" of a call is what the pattern matches against:
//     bash → the command; file tools → the path; grep → the pattern.
//
// COMPARE: opencode docs "Permissions"; Claude Code docs "settings → permissions".
// ─────────────────────────────────────────────────────────────────────────────

import type { ToolUseBlock } from "./types.ts";
import type { PermissionGate } from "./agent/loop.ts";

export type Decision = "allow" | "ask" | "deny";

export interface PermissionRule {
  /** Tool name, or "*" for any tool. */
  tool: string;
  /** Glob-ish pattern on the call's subject; `*` matches anything. Omit = match all. */
  pattern?: string;
  decision: Decision;
}

/** What the UI answers when asked. */
export type PromptAnswer = "once" | "always" | "deny";

export const READ_ONLY_TOOLS = new Set(["read_file", "list_files", "grep"]);

// TODO(2.4a): What should a rule pattern be matched against?
// HINT: bash → input.command; read_file/write_file/edit_file/list_files → input.path;
//       grep → input.pattern; anything else → "". Coerce to string; missing → "".
export function subjectOf(call: ToolUseBlock): string {
  throw new Error("TODO(2.4a): subjectOf");
}

// TODO(2.4b): Glob match where `*` matches any run of characters (including none)
//             and everything else is literal. The WHOLE subject must match.
// HINT: Escape regex specials in each literal piece, join pieces with ".*",
//       wrap in ^…$ and use the "s" flag so `*` also crosses newlines.
// HINT: Escape helper: s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
// GOTCHA: "git *" should match "git status" but NOT "git" — and that's fine.
export function matchPattern(pattern: string, subject: string): boolean {
  throw new Error("TODO(2.4b): matchPattern");
}

// TODO(2.4c): Evaluate the rules for a call.
// HINT: Collect the rules that match (rule.tool is call.name or "*", AND the
//       pattern is absent or matchPattern matches subjectOf(call)).
// HINT: Precedence: any matching "deny" wins; else any "allow"; else any "ask".
//       (Deny-wins is the safe choice: an allow rule can never punch a hole in a deny.)
// HINT: No matching rule → default: READ_ONLY_TOOLS are "allow", everything else "ask".
// TEST: bun test tests/permissions.test.ts
export function evaluate(rules: PermissionRule[], call: ToolUseBlock): Decision {
  throw new Error("TODO(2.4c): evaluate");
}

// TODO(2.4d): The gate the loop calls.
// HINT: check(call): evaluate → "allow" → true, "deny" → false,
//       "ask" → await this.prompt(call):
//          "once"   → true
//          "always" → push { tool: call.name, pattern: subjectOf(call), decision: "allow" } then true
//          "deny"   → false
// HINT: With no prompt function (headless mode), "ask" → false. Safer default.
export class PermissionChecker implements PermissionGate {
  constructor(
    public rules: PermissionRule[] = [],
    private prompt?: (call: ToolUseBlock) => Promise<PromptAnswer>,
  ) {}

  async check(call: ToolUseBlock): Promise<boolean> {
    throw new Error("TODO(2.4d): PermissionChecker.check");
  }
}

/** A gate that allows everything — for `--yolo` mode and tests. [GIVEN] */
export const allowAll: PermissionGate = { check: async () => true };
