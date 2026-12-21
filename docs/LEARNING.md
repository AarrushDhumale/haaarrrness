# Study guide

Use this guide to learn how a coding agent operates. The code is complete, so read each part and then change it.

## Read first

- Thorsten Ball, [How to Build an Agent](https://ampcode.com/how-to-build-an-agent)
- Anthropic, [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)

## Order of study

| Step | Subject | Files | Test group |
|---|---|---|---|
| 1 | Agent loop and streaming | `types.py`, `providers/`, `agent/loop.py` | `test_1_` |
| 2 | Tools and permissions | `tools/`, `permissions.py` | `test_2_` |
| 3 | Providers and caching | `providers/` | `test_3_` |
| 4 | Sessions and compaction | `session/`, `agent/compaction.py` | `test_4_` |
| 5 | Modes and undo | `modes.py`, `safety.py`, `checkpoints.py` | `test_5_` |
| 6 | Explanations and events | `explain.py`, `trace.py` | `test_6_` |
| 7 | Model routing | `routing.py` | `test_7_` |
| 8 | Workflows | `workflows/` | `test_8_` |
| 9 | Subagents | `agents/` | `test_9_` |
| 10 | Efficiency | `bench.py`, `budget.py`, `agent/context.py` | `test_10_` |
| 11 | Skills and data extraction | `skills.py`, `tools/extract.py` | `test_11_` |

The files are in `haaarrr/`. To run one group, use `.venv/bin/pytest -k "test_2_"`.

## More reading

- Anthropic, [Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents)
- Anthropic, [Effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- Aider, [Edit formats](https://aider.chat/docs/more/edit-formats.html)
- [12-Factor Agents](https://github.com/humanlayer/12-factor-agents)
- OpenRouter: [streaming](https://openrouter.ai/docs/api/reference/streaming), [tool calling](https://openrouter.ai/docs/guides/features/tool-calling), [prompt caching](https://openrouter.ai/docs/guides/best-practices/prompt-caching)
- Ollama, [OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility)
- [Model Context Protocol](https://modelcontextprotocol.io)

## Other agents to study

- [mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent)
- [opencode](https://github.com/sst/opencode)
- [Codex](https://github.com/openai/codex)
- [Aider](https://github.com/Aider-AI/aider)
