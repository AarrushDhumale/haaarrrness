---
name: extract-structured
description: Pull structured data out of text into validated JSON
mode: both
---
# Extract structured data

1. Agree on the fields wanted. If the user has not said, propose a small schema and show it.
2. Use the extract tool with that JSON schema; do not hand-write the JSON.
3. If a value is not present in the text, use null instead of guessing.
4. Show the result and point out any fields you were unsure about.
5. For many documents, process them one at a time and keep the schema identical.
