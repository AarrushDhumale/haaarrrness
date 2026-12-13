---
name: write-tests
description: Write focused tests for existing code and run them
mode: code
---
# Write tests

1. Read the code under test and any existing tests, to copy the project's style and framework.
2. List behaviours to cover: the normal case, edge cases (empty, boundary, large), and failure cases.
3. One behaviour per test, with a name that states it. Keep each test short and independent.
4. Run the tests. A new test should pass on correct code; if it fails, decide whether the test or the code is wrong and say which.
5. Prefer real objects and small fakes over heavy mocking.

Report what is covered and what is not.
