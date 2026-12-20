"""Canonical mathematical notation for generated educational content."""
import re

# Preserve source quotations and machine-readable fields.
_SKIP = {"evidence", "editor_state", "id", "type", "kind", "template_id", "url", "source_id"}
_FORMULAS = {"formula", "equation", "expression"}

def math_notation(text: str, *, formula: bool = False) -> str:
    if formula:
        return (re.sub(r"\\(?:cdot|times)\b|[×⋅∙*]", "·", text)
                .replace(r"\div", ":").replace("÷", ":").replace("-", "−"))
    # Only interpret operators between mathematical operands in ordinary prose.
    pattern = r"(https?://\S+|www\.\S+)|(?<=\d)([ \t]*)([×⋅∙*÷xхXХ−-])(?=[ \t]*\d)"
    def replace(match):
        if match[1]:
            return match[0]
        op = match[3]
        if op == "-" and not match[2]:
            # A compact numeric range may be a date or an identifier.
            return match[0]
        return match[2] + ("−" if op == "-" else ":" if op == "÷" else "−" if op == "−" else "·")
    text = re.sub(pattern, replace, text)
    return re.sub(r"(?<=\d)[ \t]*<=[ \t]*(?=\d)|(?<=\d)[ \t]*>=[ \t]*(?=\d)|(?<=\d)[ \t]*!=[ \t]*(?=\d)",
                  lambda m: " " + ("≤" if "<=" in m[0] else "≥" if ">=" in m[0] else "≠") + " ", text)

def normalize_generated_math(value, key=""):
    if key in _SKIP:
        return value
    if isinstance(value, str):
        return math_notation(value, formula=key in _FORMULAS)
    if isinstance(value, list):
        return [normalize_generated_math(item, key) for item in value]
    if isinstance(value, dict):
        return {k: normalize_generated_math(v, k) for k, v in value.items()}
    return value
