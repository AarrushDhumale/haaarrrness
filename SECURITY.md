# Security

## How to report a vulnerability

Do not open a public issue.

1. Open the **Security** tab of the GitHub repository.
2. Select **Report a vulnerability**.
3. Give the steps to reproduce the problem and tell what the effect is.

## Trust model

Do not start haaarrr in a project that you do not trust. The protections below decrease the risk, but they do not remove it.

A project cannot do these things with its files:

- Change an API address, so that your API key goes to a different server.
- Select hook files, MCP server files or an editor command.
- Approve a tool call for you.

To do this, haaarrr obeys these rules:

- A project `.env` file can set only the keys in `PROJECT_ENV_KEYS` in `haaarrr/config.py`. haaarrr ignores other keys and shows a warning.
- haaarrr ignores `allow` rules in `.haaarrr/permissions.json`. `ask` and `deny` rules apply.
- haaarrr keeps your "always allow" answers in `~/.haaarrr/approvals/`, not in the project.

A project can still do these things:

| Item | Possible effect |
|---|---|
| `.env` | It can set an API key or a model, if your shell did not set it. Requests then go to the account of another person. It can also increase the cost limit, if you did not set one. |
| `.haaarrr/skills/` | It can add instructions for the model. A skill can replace a built-in skill. |
| `AGENTS.md`, `CLAUDE.md` | They add instructions for the model. haaarrr also reads them from parent directories. |

Before you use haaarrr in a project from another person, examine these files.

## Limits of the protections

- The path check applies to file tools. It does not apply to the shell.
- The shell command classifier is not a security boundary.
- The sandbox is off by default. `--sandbox auto` continues without isolation if no sandbox tool is installed.
- Hooks and MCP servers are programs that run with your permissions.
- Text in files and tool results can instruct the model to do harmful actions. Examine each request before you approve it.

To get isolation, use `--sandbox bwrap`, `--sandbox docker` or `--sandbox podman`. You can also run haaarrr in a virtual machine or a container.

## Supported versions

Only the newest version on `main` gets corrections.
