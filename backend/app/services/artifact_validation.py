from fastapi import HTTPException
from jsonschema import Draft202012Validator

# Temporary v1 contract; see ARTIFACT_SCHEMAS.md.
SCHEMAS: dict[str, dict] = {
    "quiz": {
        "type": "object", "required": ["questions"], "additionalProperties": False,
        "properties": {"questions": {"type": "array", "minItems": 1, "items": {
            "type": "object", "required": ["question", "options", "correct_index"], "additionalProperties": False,
            "properties": {"question": {"type": "string", "minLength": 1}, "options": {"type": "array", "minItems": 2, "items": {"type": "string", "minLength": 1}}, "correct_index": {"type": "integer", "minimum": 0}}}}},
    },
    "presentation": {
        "type": "object", "required": ["slides"], "additionalProperties": False,
        "properties": {"slides": {"type": "array", "minItems": 1, "items": {
            "type": "object", "required": ["title", "body"], "additionalProperties": False,
            "properties": {"title": {"type": "string", "minLength": 1}, "body": {"type": "string"}}}}},
    },
    "infographic": {
        "type": "object", "required": ["sections"], "additionalProperties": False,
        "properties": {"sections": {"type": "array", "minItems": 1, "items": {
            "type": "object", "required": ["heading", "text"], "additionalProperties": False,
            "properties": {"heading": {"type": "string", "minLength": 1}, "text": {"type": "string"}}}}},
    },
}


def validate_content(artifact_type: str, content: dict) -> None:
    validator = Draft202012Validator(SCHEMAS[artifact_type])
    errors = sorted(validator.iter_errors(content), key=lambda error: list(map(str, error.path)))
    if errors:
        error = errors[0]
        path = ".".join(map(str, error.path)) or "content"
        raise HTTPException(status_code=422, detail=f"Invalid artifact content at {path}: {error.message}")
    if artifact_type == "quiz":
        for index, question in enumerate(content["questions"]):
            if question["correct_index"] >= len(question["options"]):
                raise HTTPException(status_code=422, detail=f"Invalid artifact content at questions.{index}.correct_index")
