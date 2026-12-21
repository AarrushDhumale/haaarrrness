# How to add functions

Add tests for each extension. Refer to [CONTRIBUTING.md](../CONTRIBUTING.md).

## Add a skill

A skill is a set of instructions that the model loads when it needs them.

1. Make the directory `haaarrr/skills_builtin/<name>/`. For a personal skill, use `~/.haaarrr/skills/<name>/`.
2. Make a `SKILL.md` file in that directory:

   ```markdown
   ---
   name: my-skill
   description: One line that tells when to use the skill
   mode: both
   ---
   The instructions for the model.
   ```

`name` and `description` are necessary. `mode` is `code`, `chat` or `both`.

## Add a tool

1. Make a file in `haaarrr/tools/`.
2. Make a class that obeys the `Tool` protocol in `haaarrr/tools/tool.py`. It needs `name`, `description`, `input_schema`, `read_only` and an async `execute(input, ctx)` method.
3. For an expected failure, raise `ToolError`.
4. For a file path, use the path check in `haaarrr/tools/paths.py`.
5. Add the tool to `default_tools` in `haaarrr/tools/index.py`.

Set `read_only` to `True` only if the tool does not change files or run commands. This flag does not remove the approval request. To do that, add the tool name to `READ_ONLY_TOOLS` in `haaarrr/permissions.py`.

To add a tool without a change to haaarrr, use an [MCP server](CONFIG.md#mcp-server-file).

## Add a provider

1. Make a file in `haaarrr/providers/`.
2. Obey the `Provider` protocol in `haaarrr/providers/provider.py`.
3. Report each failure as an `error` event.
4. Send one `message_done` event after a successful stream.
5. Connect the provider in `haaarrr/cli.py`.

Use `haaarrr/providers/anthropic.py` as an example.

## Add a workflow

1. Add the name and the steps to `WORKFLOW_STEPS` in `haaarrr/workflows/base.py`.
2. Add the function to `haaarrr/workflows/patterns.py`.
3. Connect the name in `run_workflow` in `haaarrr/workflows/selector.py`.
4. Change the selector prompt and the tests.
