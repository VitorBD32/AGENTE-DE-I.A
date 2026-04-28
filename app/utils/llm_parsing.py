import json
from typing import Any, Optional
import re


def extract_first_json_object(text: str) -> Optional[Any]:
    """Find and parse the first JSON object or array in `text`.
    Returns the parsed JSON or None if not found/parsable.
    """
    if not text:
        return None
    # remove markdown code fences frequently returned by LLMs
    text = re.sub(r"```json\s*", "", text, flags=re.IGNORECASE)
    text = text.replace("```", "")

    # quick pass: if whole output is already JSON-ish
    stripped = text.strip()
    if (stripped.startswith('{') and stripped.endswith('}')) or (stripped.startswith('[') and stripped.endswith(']')):
        try:
            return json.loads(stripped)
        except Exception:
            pass

    # find first opening bracket
    opens = {'{': '}', '[': ']'}
    for i, ch in enumerate(text):
        if ch in opens:
            stack = [ch]
            j = i + 1
            in_string = False
            escaped = False
            while j < len(text) and stack:
                c = text[j]
                if in_string:
                    if escaped:
                        escaped = False
                    elif c == '\\':
                        escaped = True
                    elif c == '"':
                        in_string = False
                    j += 1
                    continue

                if c == '"':
                    in_string = True
                elif c in opens:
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
