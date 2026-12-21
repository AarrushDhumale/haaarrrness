# Examples

These screenshots come from real sessions with the model `deepseek/deepseek-v4.1-flash-1214`. Each session used a small demonstration project and the `bwrap` sandbox. Your results can be different.

## Correct failed tests

The request was: "Some tests fail. Find the causes and fix them."

The agent asked for approval before it changed a file:

![Approval window for a file edit](images/permission.png)

It corrected two defects and ran the tests again. The **Files** panel marks the files that it read and edited.

![Result of the bug correction](images/tui.png)

## Learn how code operates

The agent can read a file and give a short explanation.

![Explanation of the agent loop](images/explain.png)

## Use subagents for a review

The request asked for two subagents. One examined the code for defects. The other examined the tests.

![Summary from two subagents](images/subagents.png)

Select **Activity** to see each subagent, its status and its cost.

![Diagram of the main agent and two subagents](images/activity.png)
