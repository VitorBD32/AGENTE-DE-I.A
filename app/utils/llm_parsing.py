import json
from typing import Any, Optional


def extract_first_json_object(text: str) -> Optional[Any]:
    """Find and parse the first JSON object or array in `text`.
    Returns the parsed JSON or None if not found/parsable.
    """
    if not text:
        return None
    # find first opening bracket
    opens = {'{': '}', '[': ']'}
    for i, ch in enumerate(text):
        if ch in opens:
            stack = [ch]
            j = i + 1
            while j < len(text) and stack:
                c = text[j]
                if c in opens:
                    stack.append(c)
                elif c == opens.get(stack[-1], ''):
                    stack.pop()
                j += 1
            if not stack:
                candidate = text[i:j]
                try:
                    return json.loads(candidate)
                except Exception:
                    # fall through to continue searching
                    continue
    return None
