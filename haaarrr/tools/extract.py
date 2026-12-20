"""extract.py: turn messy text into validated JSON.   [YOU: 11.3]

Models are good at pulling fields out of prose and bad at being consistent.
The fix is to VALIDATE their output against a schema and retry with the
error message once. This module is the validator plus a tool wrapper.
"""

from __future__ import annotations

import json
import re
from typing import Any

from haaarrr.providers.provider import Provider, ProviderRequest, complete
from haaarrr.tools.tool import ToolContext, ToolError
from haaarrr.types import text_of, user_text

_TYPES: dict[str, type | tuple[type, ...]] = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "array": list,
    "object": dict,
}


# TODO(11.3a): A minimal JSON-schema validator. Return a list of error strings (empty = valid).
# HINT: Support: "type" (string, integer, number, boolean, array, object, null), "properties", "required",
#       "items", "enum". Ignore every other keyword.
# HINT: Errors are f"{path}: message" where path starts as "$" and grows: "$.name", "$.items[2]".
#       Messages: "expected string", "missing required property 'x'", "not one of [..]" (for enum).
# GOTCHA: in Python bool is a subclass of int, so True would pass as an "integer". Reject bool for
#         integer and number explicitly.
# GOTCHA: if the type check fails, report it and do NOT descend into properties/items.
def validate_against_schema(value: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    errors: list[str] = []
    expected = schema.get("type")
    if isinstance(expected, str):
        if expected == "null":
            ok = value is None
        elif expected == "boolean":
            ok = isinstance(value, bool)
        elif expected == "integer":
            ok = isinstance(value, int) and not isinstance(value, bool)
        elif expected == "number":
            ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        elif expected == "string":
            ok = isinstance(value, str)
        elif expected == "array":
            ok = isinstance(value, list)
        elif expected == "object":
            ok = isinstance(value, dict)
        else:
            ok = True
        if not ok:
            return [f"{path}: expected {expected}"]

    enum = schema.get("enum")
    if isinstance(enum, list) and value not in enum:
        errors.append(f"{path}: not one of {enum}")

    if isinstance(value, dict):
        required = schema.get("required")
        if isinstance(required, list):
            for key in required:
                if isinstance(key, str) and key not in value:
                    errors.append(f"{path}: missing required property '{key}'")
        properties = schema.get("properties")
        if isinstance(properties, dict):
            for key, subschema in properties.items():
                if key in value and isinstance(subschema, dict):
                    errors.extend(validate_against_schema(value[key], subschema, f"{path}.{key}"))

    if isinstance(value, list):
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                errors.extend(validate_against_schema(item, items, f"{path}[{index}]"))
    return errors


def find_json(raw: str) -> Any:
    """Pull the first JSON object or array out of a model reply (it may be wrapped in prose or fences). [GIVEN]"""
    m = re.search(r"(\{.*\}|\[.*\])", raw, re.DOTALL)
    if not m:
        raise ValueError("no JSON found")
    return json.loads(m.group(1))


class ExtractTool:
    name = "extract"
    description = (
        "Extract structured data from text. Give the text and a JSON schema; returns validated JSON. "
        "Use for pulling fields, entities or tables out of documents, logs or emails."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "The source text"},
            "schema": {"type": "object", "description": "JSON schema of the desired result"},
        },
        "required": ["text", "schema"],
    }
    read_only = True

    def __init__(self, provider: Provider, model: str) -> None:
        self.provider = provider
        self.model = model

    # TODO(11.3b): Extract, validate, retry once.
    # HINT: prompt = f"Extract data from the text as JSON matching this schema. Reply with ONLY the JSON.\nSchema: {json.dumps(schema)}\n\nText:\n{text}"
    #       Up to 2 attempts: ask via complete(self.provider, ProviderRequest(model=..., system="You extract data.",
    #       messages=[user_text(prompt)], tools=[], max_tokens=2000)); data = find_json(text_of(ev["message"]));
    #       errors = validate_against_schema(data, schema).
    #       No errors -> return json.dumps(data, indent=2).
    #       Otherwise (or ValueError from find_json) -> second attempt's prompt appends
    #       f"\n\nYour previous answer was invalid: {errors}. Fix it."
    # HINT: Still invalid after the second attempt -> raise ToolError("Could not extract valid data: ...errors").
    async def execute(self, input: dict[str, Any], ctx: ToolContext) -> str:
        text = str(input.get("text") or "")
        schema_value = input.get("schema")
        schema: dict[str, Any] = schema_value if isinstance(schema_value, dict) else {}
        base_prompt = (
            "Extract data from the text as JSON matching this schema. Reply with ONLY the JSON.\n"
            f"Schema: {json.dumps(schema)}\n\nText:\n{text}"
        )
        errors: list[str] = []
        for attempt in range(2):
            prompt = base_prompt
            if attempt > 0:
                prompt += f"\n\nYour previous answer was invalid: {errors}. Fix it."
            try:
                event = await complete(
                    self.provider,
                    ProviderRequest(
                        model=self.model,
                        system="You extract data.",
                        messages=[user_text(prompt)],
                        tools=[],
                        max_tokens=2000,
                    ),
                )
            except Exception as e:
                raise ToolError(f"Could not extract valid data: {e}") from None
            try:
                data = find_json(text_of(event["message"]))
            except (ValueError, json.JSONDecodeError) as e:
                errors = [str(e)]
                continue
            errors = validate_against_schema(data, schema)
            if not errors:
                return json.dumps(data, indent=2)
        raise ToolError(f"Could not extract valid data: {errors}")
