import { describe, expect, test } from "bun:test";
import { parseArgs } from "../src/cli.ts";

describe("TODO(1.1a) parseArgs", () => {
  test("defaults", () => {
    expect(parseArgs([])).toEqual({ json: false, continueLast: false, yolo: false, help: false });
  });

  test("short and long flags", () => {
    expect(parseArgs(["-p", "fix it", "--json", "-m", "claude-x", "--yolo"])).toEqual({
      prompt: "fix it",
      json: true,
      model: "claude-x",
      continueLast: false,
      yolo: true,
      help: false,
    });
    expect(parseArgs(["--print", "a", "--model", "b", "--resume", "id1"])).toMatchObject({
      prompt: "a",
      model: "b",
      resume: "id1",
    });
    expect(parseArgs(["-c"]).continueLast).toBe(true);
    expect(parseArgs(["--continue"]).continueLast).toBe(true);
    expect(parseArgs(["-r", "x"]).resume).toBe("x");
    expect(parseArgs(["-h"]).help).toBe(true);
    expect(parseArgs(["--help"]).help).toBe(true);
  });

  test("errors", () => {
    expect(() => parseArgs(["-p"])).toThrow("Missing value for -p");
    expect(() => parseArgs(["--model"])).toThrow("Missing value for --model");
    expect(() => parseArgs(["--wat"])).toThrow("Unknown option: --wat");
  });
});
