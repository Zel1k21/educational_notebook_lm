from app.services.prompt_loader import build_prompt

for artifact_type in ["presentation", "quiz", "infographic"]:
    prompt = build_prompt(
        artifact_type=artifact_type,
        parameters={
            "topic": "Фотосинтез",
            "subject": "Биология",
            "grade": 6
        },
        source_text="Растения используют энергию света."
    )

    print(artifact_type)
    print(prompt["user_prompt"])
    print("Temperature:", prompt["temperature"])
    print("-" * 50)