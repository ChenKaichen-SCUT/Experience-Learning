"""Transport validity and authorized tool argument checks shared by all configurations."""

import json
from fd6_assets import Draft7Validator


def transport_issue(choice):
    if choice.get("finish_reason") in ("length", "content_filter"):
        return "truncated_or_filtered"
    m = choice.get("message")
    if not isinstance(m, dict):
        return "transport_error"
    calls = m.get("tool_calls") or []
    ids = [c.get("id") for c in calls]
    if any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids)):
        return "invalid_batch_id"
    for c in calls:
        try:
            if not isinstance(json.loads(c["function"]["arguments"]), dict):
                return "invalid_arguments_json"
        except (KeyError, TypeError, ValueError):
            return "invalid_arguments_json"
    return None


def argument_error(name, args, schemas):
    menu = {s["function"]["name"]: s["function"]["parameters"] for s in schemas}
    if name not in menu:
        return "unregistered_tool"
    if not Draft7Validator(menu[name]).is_valid(args):
        return "invalid_arguments"
    if name == "search" and not args.get("query", "").strip():
        return "empty_query"
    return None
