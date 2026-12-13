#!/usr/bin/env bun
// Entry point. [GIVEN] All the logic lives in cli.ts so it can be tested.
import { main } from "./cli.ts";

main(process.argv.slice(2)).then(
  (code) => process.exit(code),
  (err) => {
    console.error(err instanceof Error ? err.stack ?? err.message : err);
    process.exit(1);
  },
);
