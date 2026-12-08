"""A single generic format intervention. Rule bodies and trajectory text pass through unchanged."""

import difflib
from study import OUT, write
import upstream as official

OLD_HEADER = "<OPERATION> <RULE NUMBER>: <RULE>"
NEW_HEADER = (
    "Write each operation on its own line, in uppercase, with a colon and a space before the rule text. "
    "End the rule text with a period."
)
OLD_EXAMPLES = """AGREE <EXISTING RULE NUMBER>: <EXISTING RULE>
REMOVE <EXISTING RULE NUMBER>: <EXISTING RULE>
EDIT <EXISTING RULE NUMBER>: <NEW MODIFIED RULE>
ADD <NEW RULE NUMBER>: <NEW RULE>"""
NEW_EXAMPLES = """These lines illustrate syntax only:
AGREE 1: First sentence.
REMOVE 2: Second sentence.
EDIT 3: Revised third sentence.
ADD: New sentence.

Use the integer displayed next to the targeted rule in the current list for AGREE, REMOVE or EDIT. Only target an existing rule. A numbered blank line contains no rule. For AGREE and REMOVE, copy the full current text of that rule. For EDIT, write the revised rule text. For ADD, omit the number and write the new rule text. Use the actual rule wording for this task. Do not include example labels or formatting placeholders in the rule text."""


def format_blocks():
    old = official.human.FORMAT_RULES_OPERATION_TEMPLATE
    assert old.count(OLD_HEADER) == old.count(OLD_EXAMPLES) == 1
    return old, old.replace(OLD_HEADER, NEW_HEADER).replace(OLD_EXAMPLES, NEW_EXAMPLES)


def p1_messages(original):
    old, new = format_blocks()
    messages = [dict(m) for m in original]
    assert len(messages) == 1 and messages[0]["content"].count(old) == 1
    messages[0]["content"] = messages[0]["content"].replace(old, new)
    return messages


def prove_syntax():
    old, new = format_blocks()
    dummy = [("First sentence.", 2), ("Second sentence.", 2), ("Third sentence.", 2)]
    operations = "\n".join(NEW_EXAMPLES.splitlines()[1:5])
    parsed = official.rules.parse_rules(operations)
    assert parsed == [
        ("AGREE 1", "First sentence."),
        ("REMOVE 2", "Second sentence."),
        ("EDIT 3", "Revised third sentence."),
        ("ADD", "New sentence."),
    ]
    outcome = dict(
        official.rules.update_rules(dummy.copy(), parsed.copy(), list_full=False)
    )
    assert outcome == {
        "First sentence.": 3,
        "Second sentence.": 1,
        "Revised third sentence.": 3,
        "New sentence.": 2,
    }
    assert official.rules.update_rules(
        [], official.rules.parse_rules("ADD: New sentence."), False
    ) == [("New sentence.", 2)]
    # Diff the entire actual upstream source template file, not an isolated snippet.
    source = (
        official.source("prompts/templates/human.py").decode().replace("\r\n", "\n")
    )
    assert source.count(old) == 1
    delta = difflib.unified_diff(
        source.splitlines(True),
        source.replace(old, new).splitlines(True),
        fromfile="a/prompts/templates/human.py",
        tofile="b/prompts/templates/human.py",
    )
    write(OUT / "prompt_diff.patch", "".join(delta).encode())
