import asyncio
import json

from app.services.cloudru_client import generate_artifact


async def create_lesson(parameters: dict, source_text: str = "", *, files=()) -> dict:
    parameters = {"duration_minutes": 40, **parameters}
    duration = parameters["duration_minutes"]
    if type(duration) is not int or duration < 1:
        raise ValueError("Длительность урока должна быть целым положительным числом")

    plan = await generate_artifact(
        "lesson_plan", parameters, source_text, files=files
    )

    actual_duration = sum(stage["duration_minutes"] for stage in plan["stages"])
    if actual_duration != duration:
        raise ValueError(
            f"Этапы конспекта занимают {actual_duration} мин. вместо {duration} мин."
        )

    context = (
        f"{source_text}\n\n"
        "Используй конспект ниже, чтобы согласовать материал с целями урока. "
        "Факты бери из исходного материала и приложенных документов.\n"
        + json.dumps(plan, ensure_ascii=False)
    )

    presentation, quiz = await asyncio.gather(
        generate_artifact("presentation", parameters, context, files=files),
        generate_artifact("quiz", parameters, context, files=files),
    )

    return {"lesson_plan": plan, "presentation": presentation, "quiz": quiz}