"""truncate.py: cap tool output so one command can't eat the context window.   [YOU: 2.3a]"""

from __future__ import annotations

import math


# TODO(2.3a): If len(text) <= max_chars return it unchanged. Otherwise keep the
#             head and the tail and cut out the MIDDLE.
# HINT: head = text[: max_chars // 2], tail = last math.ceil(max_chars / 2) chars.
#       Careful: text[-0:] is the WHOLE string. Use text[len(text) - tail_len:].
# HINT: Joined by a marker:  f"\n\n... [{removed} characters truncated] ...\n\n"
#       where removed = len(text) - head_len - tail_len.
# WHY the middle: errors and summaries tend to sit at the END of output and
#     the command/context at the START. The boring bulk is in between.
# TEST: pytest tests/tools/test_basics.py
def truncate_middle(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    head_len = max_chars // 2
    tail_len = math.ceil(max_chars / 2)
    head = text[:head_len]
    tail = text[len(text) - tail_len :]
    removed = len(text) - head_len - tail_len
    return f"{head}\n\n... [{removed} characters truncated] ...\n\n{tail}"
