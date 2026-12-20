from fastapi import HTTPException
from jsonschema import Draft202012Validator
import json
from pathlib import Path

_PRESENTATION_SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "data" / "rokfor-schema.json").read_text(encoding="utf-8"))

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
    "notes": {
        "type": "object", "required": ["sections"], "additionalProperties": False,
        "properties": {"sections": {"type": "array", "minItems": 1, "items": {
            "type": "object", "required": ["heading", "body"], "additionalProperties": False,
            "properties": {"heading": {"type": "string", "minLength": 1}, "body": {"type": "string", "minLength": 1}}}}},
    },
    "flashcards": {
        "type": "object", "required": ["cards"], "additionalProperties": False,
        "properties": {"cards": {"type": "array", "minItems": 1, "items": {
            "type": "object", "required": ["front", "back"], "additionalProperties": False,
            "properties": {"front": {"type": "string", "minLength": 1}, "back": {"type": "string", "minLength": 1}}}}},
    },
    "crossword": {
        "type": "object", "required": ["grid", "clues"], "additionalProperties": False,
        "properties": {
            "grid": {"type": "array", "minItems": 1, "maxItems": 30, "items": {"type": "string", "minLength": 1, "maxLength": 30, "pattern": "^[#A-ZА-ЯЁ]+$"}},
            "clues": {"type": "array", "minItems": 1, "items": {
                "type": "object", "required": ["number", "direction", "row", "col", "clue", "answer"], "additionalProperties": False,
                "properties": {
                    "number": {"type": "integer", "minimum": 1},
                    "direction": {"enum": ["across", "down"]},
                    "row": {"type": "integer", "minimum": 0},
                    "col": {"type": "integer", "minimum": 0},
                    "clue": {"type": "string", "minLength": 1},
                    "answer": {"type": "string", "minLength": 2, "pattern": "^[A-ZА-ЯЁ]+$"},
                },
            }},
        },
    },
    "lesson_plan": {
        "type": "object",
        "required": ["title", "objectives", "stages"],
        "additionalProperties": False,
        "properties": {
            "title": {"type": "string", "minLength": 1},
            "objectives": {
                "type": "array",
                "minItems": 1,
                "items": {"type": "string", "minLength": 1},
            },
            "stages": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "required": ["title", "duration_minutes", "activity"],
                    "additionalProperties": False,
                    "properties": {
                        "title": {"type": "string", "minLength": 1},
                        "duration_minutes": {"type": "integer", "minimum": 1},
                        "activity": {"type": "string", "minLength": 1},
                        "start_minute": {"type": "integer", "minimum": 0},
                        "end_minute": {"type": "integer", "minimum": 1},
                    },
                },
            },
            "recommended_materials": {
                "type": "array", "minItems": 2, "maxItems": 2,
                "items": {
                    "type": "object", "required": ["type", "reason"], "additionalProperties": False,
                    "properties": {
                        "type": {"enum": ["quiz", "presentation", "infographic", "flashcards", "crossword", "fill_in_the_blank"]},
                        "reason": {"type": "string", "minLength": 15},
                    },
                },
            },
        },
    },
    "fill_in_the_blank": {
        "type": "object", "required": ["tasks"], "additionalProperties": False,
        "properties": {"tasks": {"type": "array", "minItems": 1, "maxItems": 12, "items": {
            "type": "object", "required": ["text", "bank"], "additionalProperties": False,
            "properties": {
                "text": {"type": "string", "minLength": 20, "pattern": "\\[\\[[^\\[\\]]+\\]\\]"},
                "bank": {"type": "boolean"},
            },
        }}},
    },
}

for _kind in ("quiz", "presentation", "infographic", "notes", "flashcards", "crossword", "lesson_plan", "fill_in_the_blank"):
    SCHEMAS[_kind]["properties"]["editor_state"] = {"type": "object"}

_LEGACY_PRESENTATION_SCHEMA = SCHEMAS["presentation"]
SCHEMAS["presentation"] = {
    "anyOf": [
        _LEGACY_PRESENTATION_SCHEMA,
        {**_PRESENTATION_SCHEMA, "properties": {**_PRESENTATION_SCHEMA["properties"], "editor_state": {"type": "object"}}},
    ]
}
SCHEMAS["presentation"]["anyOf"][1]["additionalProperties"] = False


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
    if artifact_type == "presentation" and "schema_version" in content:
        slides = content["slides"]
        ids = [slide["id"] for slide in slides]
        if len(set(ids)) != len(ids):
            raise HTTPException(status_code=422, detail="Invalid presentation: duplicate slide IDs")
        for index, slide in enumerate(slides):
            kind = slide["template_id"]
            if kind == "quiz_question":
                if index + 1 >= len(slides) or slides[index + 1]["template_id"] != "quiz_answer" or slides[index + 1]["reveal_of"] != slide["id"]:
                    raise HTTPException(status_code=422, detail="Invalid presentation: quiz answer must follow its question")
                options = [slide["fields"][f"option_{n}_text"].strip().casefold() for n in range(1, 5)]
                if len(set(options)) != 4:
                    raise HTTPException(status_code=422, detail="Invalid presentation: quiz options must differ")
            if kind == "quiz_answer" and (index == 0 or slides[index - 1]["template_id"] != "quiz_question" or slide["reveal_of"] != slides[index - 1]["id"]):
                raise HTTPException(status_code=422, detail="Invalid presentation: answer has no preceding question")
            if kind == "donut_chart" and abs(sum(slide["fields"][f"part_{n}_value"] for n in range(1, 5)) - 100) > 0.01:
                raise HTTPException(status_code=422, detail="Invalid presentation: donut proportions must total 100")
            for field, phrase in slide.get("highlights", {}).items():
                if phrase not in slide["fields"].get(field, ""):
                    raise HTTPException(status_code=422, detail=f"Invalid presentation: highlight {field} is absent from the field")
    if artifact_type == "crossword":
        grid = content["grid"]
        width = len(grid[0])
        if any(len(row) != width for row in grid):
            raise HTTPException(status_code=422, detail="Invalid artifact content: crossword grid must be rectangular")
        used_numbers: set[tuple[int, str]] = set()
        for index, clue in enumerate(content["clues"]):
            key = (clue["number"], clue["direction"])
            if key in used_numbers:
                raise HTTPException(status_code=422, detail=f"Invalid artifact content at clues.{index}: duplicate number and direction")
            used_numbers.add(key)
            for offset, letter in enumerate(clue["answer"]):
                row = clue["row"] + (offset if clue["direction"] == "down" else 0)
                col = clue["col"] + (offset if clue["direction"] == "across" else 0)
                if row >= len(grid) or col >= width or grid[row][col] != letter:
                    raise HTTPException(status_code=422, detail=f"Invalid artifact content at clues.{index}: answer does not match grid")
    if artifact_type == "fill_in_the_blank":
        import re

        for index, task in enumerate(content["tasks"]):
            matches = re.findall(r"\[\[([^\[\]]+)\]\]", task["text"])
            if not 1 <= len(matches) <= 8 or any(not re.fullmatch(r"[^\W_]+(?:[-’'][^\W_]+)*", answer, re.UNICODE) for answer in matches):
                raise HTTPException(status_code=422, detail=f"Invalid artifact content at tasks.{index}.text")
    if artifact_type == "lesson_plan" and "recommended_materials" in content:
        kinds = [item["type"] for item in content["recommended_materials"]]
        if len(set(kinds)) != 2:
            raise HTTPException(status_code=422, detail="Invalid artifact content: recommended material types must be different")
    if artifact_type == "lesson_plan" and any("start_minute" in stage or "end_minute" in stage for stage in content["stages"]):
        cursor = 0
        for index, stage in enumerate(content["stages"]):
            if stage.get("start_minute") != cursor or stage.get("end_minute") != cursor + stage["duration_minutes"]:
                raise HTTPException(status_code=422, detail=f"Invalid artifact content at stages.{index}: timeline must be continuous")
            cursor = stage["end_minute"]
