# How to contribute

## Before you start

- For a small correction, open a pull request.
- For a large change or a new dependency, open an issue first. Wait for agreement before you write the code.
- Report a security problem as [SECURITY.md](SECURITY.md) tells you. Do not open a public issue for it.

## Set up your environment

1. Fork the repository on GitHub.
2. Clone your fork.
3. Do the installation steps in [README.md](README.md#installation). You do not need an API key to run the tests.
4. Install `ripgrep`.

## Make a change

1. Make a branch from `main`.
2. Make the change. Keep functions small.
3. Add tests for new behavior. Change the applicable documents.
4. Run the tests:

   ```bash
   .venv/bin/pytest -q
   ```

5. Run the type check:

   ```bash
   .venv/bin/mypy haaarrr tests
   ```

6. Write a commit message of one short line that tells what changed.
7. Push the branch and open a pull request against `main`.

All tests and the type check must pass.

## Tests

The tests do not use the network. They use `FakeProvider`, `EchoProvider`, `httpx.MockTransport` and recorded streams in `tests/fixtures/`.

Many test names contain an identifier, for example `test_1_2a_...`. To run one group, use `.venv/bin/pytest -k "1_2a"`.

## Rules that the code must obey

- `Provider.stream()` reports a failure as an event. It does not raise an exception.
- `execute_tool_call()` always returns a tool result. It does not raise an exception.
- All tool results for one assistant message go into one user message, in the order of the calls.
- Compaction does not separate a `tool_use` block from its `tool_result` block.
- Deny rules and policies have priority over allow rules and `yolo`.
- Without a permission prompt, a request to ask becomes a denial.
- File tools do not access paths outside the project directory.

## Writing style for documents

The documents use ASD-STE100 Simplified Technical English as a guide:

- Write short sentences. Use a maximum of 20 words for an instruction and 25 words for a description.
- Use the active voice.
- Give one instruction in each sentence.
- Use one word for one meaning.
- Put a warning before the step that it applies to.

## Secrets

Do not commit `.env` files or API keys.

## License

Your contributions use the [MIT License](LICENSE).
