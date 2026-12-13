// The default tool set. [GIVEN] Add your own tools here as you build them.
import { bashTool } from "./bash.ts";
import { editFileTool } from "./edit-file.ts";
import { grepTool } from "./grep.ts";
import { listFilesTool } from "./list-files.ts";
import { readFileTool } from "./read-file.ts";
import { ToolRegistry } from "./tool.ts";
import { writeFileTool } from "./write-file.ts";

export function defaultTools(): ToolRegistry {
  return new ToolRegistry([readFileTool, listFilesTool, grepTool, writeFileTool, editFileTool, bashTool]);
}
