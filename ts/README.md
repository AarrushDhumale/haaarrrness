# haaarrr TypeScript exercise

This directory is an exercise, not a finished program. Each function raises `TODO(x.y)` until you write it. The product is the Python code in the parent directory.

The exercise teaches the agent loop, tools, permissions, sessions and compaction in TypeScript with [Bun](https://bun.sh).

## Setup

1. Install Bun. Refer to [bun.sh](https://bun.sh).
2. Install `ripgrep`.
3. Run these commands in the `ts/` directory:

   ```bash
   bun install
   cp .env.example .env
   ```

You need an `OPENROUTER_API_KEY` only when you run the agent.

## Procedure

1. Select the next identifier in [docs/ROADMAP.md](docs/ROADMAP.md), for example `1.2a`.
2. Open the file and read its comments.
3. Run the tests for the identifier: `bun test -t "1.2a"`.
4. Do these steps again. `bun run todo` shows the remaining items.

## Commands

| Command | Function |
|---|---|
| `bun test` | Run all tests. They fail until the code is complete. |
| `bun run typecheck` | Check the types. |
| `bun run dev` | Start the agent, after stage 1. |
