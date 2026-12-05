"""Output contracts for the isolated local research roles."""

S = {"type": "string"}


def obj(fields, required=None):
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields if required is None else required),
        "additionalProperties": False,
    }


def arr(item):
    return {"type": "array", "items": item}


def labels(*xs):
    return {"type": "string", "enum": list(xs)}


EVID = obj(
    {
        "field": labels("supported", "unsupported", "uncertain"),
        "relations": labels("complete", "partial", "uncertain"),
        "witnesses": arr(
            obj({"key": S, "quote": S, "role": labels("field", "relation")})
        ),
    }
)
BLOCK = obj(
    {
        "witnesses": arr(
            obj(
                {
                    "key": S,
                    "quote": S,
                    "role": labels("field", "relation", "observation"),
                }
            )
        ),
        "missing_or_uncertain": arr(S),
    }
)
REFLECT = obj(
    {
        "status": labels("ok", "no_insight", "unknown"),
        "stage": {
            "type": ["string", "null"],
            "enum": ["FIND", "VERIFY", "DECIDE", None],
        },
        "observed_difference": S,
        "source_event_ids": obj({"correct": arr(S), "incorrect": arr(S)}),
        "evidence": arr(obj({"event": S, "exact_quote": S})),
        "alternative_explanations": arr(S),
        "condition": S,
        "action": S,
        "why": S,
        "do_not_apply_if": S,
        "falsifier": S,
        "verification": labels("observed_only", "not_verified"),
        "confidence": {"type": "number"},
    }
)
CURATE = obj(
    {
        "edits": arr(
            obj(
                {
                    "op": labels("ADD", "MODIFY", "DELETE"),
                    "stage": S,
                    "id": S,
                    "content": S,
                    "reason": S,
                    "sources": arr(S),
                },
                required=("op", "reason", "sources"),
            )
        )
    }
)
