// ─────────────────────────────────────────────────────────────────────────────
// cli.ts — argument parsing and wiring everything together.        [YOU: 1.1]
//
//   haaarrr                       interactive REPL
//   haaarrr -p "fix the tests"    headless: run one task, print the answer, exit
//   haaarrr -p "…" --json         headless, machine-readable (you'll want this for evals in stage 7)
//   haaarrr -c                    continue the most recent session        (stage 4)
//   haaarrr -r <id>               resume a specific session                (stage 4)
//   haaarrr -m <model>            override the model
//   haaarrr --yolo                skip permission prompts (careful!)
// ─────────────────────────────────────────────────────────────────────────────

import { loadConfig } from "./config.ts";
import { OpenRouterProvider } from "./providers/openrouter.ts";
import { defaultTools } from "./tools/index.ts";
import { newToolContext } from "./tools/tool.ts";
import { buildSystemPrompt, loadProjectInstructions } from "./agent/system-prompt.ts";
import { runTurn } from "./agent/loop.ts";
import { PermissionChecker, allowAll } from "./permissions.ts";
import { SessionStore } from "./session/store.ts";
import { askPermission, startRepl } from "./ui/repl.ts";
import { textOf, type Message } from "./types.ts";

export interface CliArgs {
  prompt?: string;
  json: boolean;
  model?: string;
  resume?: string;
  continueLast: boolean;
  yolo: boolean;
  help: boolean;
}

export const HELP = `haaarrr — a tiny coding agent

Usage:
  haaarrr [options]

Options:
  -p, --print <prompt>   Run one task non-interactively and print the result
      --json             With -p: print a JSON object instead of text
  -m, --model <id>       Model to use
  -c, --continue         Continue the most recent session
  -r, --resume <id>      Resume a session by id
      --yolo             Allow every tool call without asking
  -h, --help             Show this help
`;

// TODO(1.1a): Parse argv (WITHOUT the "bun" and script path — i.e. process.argv.slice(2)).
// HINT: Walk with an index. Flags that take a value (-p, -m, -r) consume argv[++i];
//       if it's missing, throw new Error(`Missing value for ${flag}`).
// HINT: Unknown args → throw new Error(`Unknown option: ${arg}`).
// HINT: Writing this by hand is the point; in a real project, `util.parseArgs`
//       from node:util or a library like commander does it.
// TEST: bun test tests/cli.test.ts
export function parseArgs(argv: string[]): CliArgs {
  throw new Error("TODO(1.1a): parseArgs");
}

// TODO(1.1b): Wire it all up.
// HINT: Steps:
//   1. args = parseArgs(argv); help → print HELP and return 0
//   2. config = loadConfig(); no apiKey and baseUrl is still OpenRouter's →
//      print "Set OPENROUTER_API_KEY in .env (get one at openrouter.ai/keys)", return 1
//   3. provider = new OpenRouterProvider({ apiKey, baseUrl, appName, appUrl } from config)
//      tools = defaultTools(); cwd = process.cwd(); ctx = newToolContext(cwd)
//   4. system = buildSystemPrompt({ cwd, platform: process.platform,
//        date: new Date().toISOString().slice(0, 10), toolNames: tools.list().map(t => t.name),
//        projectInstructions: await loadProjectInstructions(cwd) })   ← (4.3; skip it until then)
//   5. permissions = args.yolo ? allowAll : new PermissionChecker([], args.prompt ? undefined : askPermission)
//   6. agent = { provider, model: args.model ?? config.model, system, tools, ctx,
//                maxTokens: config.maxTokens, effort: config.effort, permissions }
//   7. Sessions (stage 4): store = new SessionStore(config.sessionDir); create or
//      load (args.resume / args.continueLast → (await store.list())[0]); history from it;
//      onMessage = (m) => store.append(id, m)
//   8. args.prompt → headless: r = await runTurn(history, args.prompt, { ...agent, callbacks: { onMessage } })
//        json  → console.log(JSON.stringify({ result: textOf(last msg), stopReason, usage, sessionId }))
//        text  → console.log(textOf(last msg))
//        return r.stopReason === "end_turn" ? 0 : 1
//      else  → await startRepl({ agent, history, onMessage }); return 0
export async function main(argv: string[]): Promise<number> {
  throw new Error("TODO(1.1b): main");
}

