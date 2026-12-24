# haaarrr

haaarrr is a small coding agent for the terminal. It is written in Python and uses no agent framework. You can read all of the code and change it.

The agent can read, search and edit files. It can also run shell commands. It works with OpenRouter, with the Anthropic API, or with a local Ollama-compatible model.

![The full-screen interface after the agent corrected failed tests](docs/images/tui.png)

*A real session in which the agent corrected two defects. For more, refer to [Examples](docs/EXAMPLES.md).*

> **WARNING:** haaarrr runs shell commands and changes files on your computer. Use it only in projects that you trust. A project can contain files that change how haaarrr operates. Read [SECURITY.md](SECURITY.md) before you use haaarrr.

## Requirements

- Linux. Tests on other operating systems are not done.
- Python 3.11 or later.
- Git.
- An API key from [OpenRouter](https://openrouter.ai/keys) or Anthropic, or a local model. An API can charge money for each request.

These tools are optional:

| Tool | Function |
|---|---|
| `ripgrep` | The `grep` tool needs it. |
| `bwrap`, Docker or Podman | Each one can isolate shell commands. |
| `pdftotext` | It gets better text from PDF files. |

## Installation

1. Clone the repository:

   ```bash
   git clone https://github.com/AarrushDhumale/haaarrrness.git
   cd haaarrrness
   ```

2. Make a virtual environment and install the package:

   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -e ".[dev]"
   ```

3. Make your configuration file:

   ```bash
   cp .env.example .env
   chmod 600 .env
   ```

4. Add your `OPENROUTER_API_KEY` to the `.env` file.

## First run

Start the agent:

```bash
.venv/bin/python -m haaarrr
```

Then type a task. For example:

```text
> Find why the truncation test fails and correct it.
```

The default model is `anthropic/claude-sonnet-5.5`. To use a different model, set `HAAARRR_MODEL` or use the `-m` flag.

To run one task without the interface, use the `-p` flag:

```bash
.venv/bin/python -m haaarrr -p "Explain what scripts/benchmark.py does."
```

To use the plain text interface, use the `--plain` flag.

## Permissions

The permission level controls which actions the agent can do without your approval.

| Level | Behavior |
|---|---|
| `manual` | This is the default. The agent asks before each tool, except the tools that only read and search files. |
| `auto-safe` | The agent can also create files, edit files that it read, and run commands that it classifies as safe. |
| `yolo` | The agent does not ask. Deny rules and policies still apply. |

The shell sandbox is off by default. To use it, add `--sandbox auto`. If no sandbox tool is installed, `auto` runs commands without isolation.

## Features

- A full-screen terminal interface with Git status, a file viewer and an agent diagram, and a plain text interface
- File, search, symbol and shell tools
- Permission rules, undo, and optional git checkpoints
- Saved sessions and context compaction
- Six workflows, subagents and skills
- Model routing between a local model and a remote model
- MCP servers (stdio), hooks, and file attachments
- An evaluation runner

## How it operates

```
 CLI / TUI  ──►  agent loop  ──►  model provider  ──►  LLM API
                     │
                     ▼
                   tools  ──►  files, search, shell, MCP
```

The agent loop sends the conversation and the tool list to the model. When the model asks for a tool, the loop runs it and returns the result. The loop stops when the model answers without a tool request.

## Documentation

| Document | Contents |
|---|---|
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to make a change and send it |
| [docs/CONFIG.md](docs/CONFIG.md) | Flags, settings and configuration files |
| [docs/EXAMPLES.md](docs/EXAMPLES.md) | Screenshots of real tasks |
| [docs/TUI.md](docs/TUI.md) | How to use the full-screen interface |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Internal structure and contracts |
| [docs/EXTENDING.md](docs/EXTENDING.md) | How to add a tool, skill, provider or workflow |
| [docs/DESIGN.md](docs/DESIGN.md) | The reasons for the design decisions |
| [docs/BENCHMARKS.md](docs/BENCHMARKS.md) | Efficiency measurements |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Open work |
| [docs/LEARNING.md](docs/LEARNING.md) | A study guide for people who want to learn how agents work |
| [CHANGELOG.md](CHANGELOG.md) | Changes |

The `ts/` directory contains a TypeScript exercise. It is not a second version of haaarrr. Refer to [ts/README.md](ts/README.md).

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) and the [code of conduct](CODE_OF_CONDUCT.md).

## License

haaarrr uses the [MIT License](LICENSE).
