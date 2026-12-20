from app.services.cloudru_client import generate_artifact
from app.services.pedagogy import stage_index
from app.services.prompt_loader import load_prompt_template


async def create_lesson(parameters: dict, source_text: str = "", *, files=()) -> dict:
    duration = parameters.get("duration_minutes", load_prompt_template("lesson_plan")["defaults"]["duration_minutes"])
    if type(duration) is not int or duration < 1:
        raise ValueError("Длительность урока должна быть целым положительным числом")
    parameters = dict(parameters, duration_minutes=duration)
    plan = await generate_artifact("lesson_plan", parameters, source_text, files=files)
    bundle = {"lesson_plan": plan}
    for kind in ["presentation", *(item["type"] for item in plan["recommended_materials"])]:
        stage = plan["stages"][stage_index(plan, kind)]
        params = dict(parameters, _related=dict(bundle), _stage=stage)
        bundle[kind] = await generate_artifact(kind, params, source_text, files=files)
    return bundle
