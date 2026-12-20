import re
from fractions import Fraction



INSUFFICIENT = "В выбранных материалах недостаточно данных по теме. Добавьте источник или сократите запрос."
CONFLICT = "Источники противоречат друг другу. Проверьте выбранные материалы."
FAILED = "ИИ вернул материал с ошибками после повторной попытки."
WARNINGS = {"insufficient": INSUFFICIENT, "conflict": CONFLICT}
STAGES = {"presentation": "презентаци|слайд", "quiz": r"\bтест|викторин|квиз",
          "flashcards": "карточ|флешкарт|флэшкарт", "crossword": "кроссворд",
          "fill_in_the_blank": "пропуск|вставьте слова", "infographic": "инфографик"}


class SourceIssue(Exception):
    pass


def check_text_sources(texts):
    if not texts:
        return
    if not any(len(re.findall(r"\w", t)) >= 5 and t.strip().lower() not in
               {"титульный лист", "оглавление", "содержание"} for t in texts):
        raise SourceIssue(INSUFFICIENT)


def stage_index(plan, kind):
    for i, stage in enumerate(plan["stages"]):
        if re.search(STAGES[kind], stage["activity"], re.I):
            return i
    raise ValueError(f"Назови {kind} в activity соответствующего этапа")


def number(value):
    value = value.strip().replace("−", "-").replace(",", ".")
    if re.fullmatch(r"-?\d{1,12}(?:\.\d{1,8}|/[1-9]\d{0,8})?", value):
        return Fraction(value)


def calculation(text):
    match = re.fullmatch(r"(?:вычислите|сколько будет|найдите значение выражения)?\s*:?\s*"
                         r"([−-]?\d+(?:[.,]\d+)?)\s*([+−·×:*÷/\-])\s*([−-]?\d+(?:[.,]\d+)?)\s*[=?]?", text.strip(), re.I)
    if not match:
        return
    a, op, b = match.groups()
    x, y = number(a), number(b)
    if x is None or y is None:
        return
    if op == "+": return x + y
    if op in "-−": return x - y
    if op in "·×*": return x * y
    if y: return x / y


def check(kind, content, duration=None):
    if kind == "lesson_plan":
        if duration is not None and sum(s["duration_minutes"] for s in content["stages"]) != duration:
            raise ValueError(f"Сумма длительностей должна быть {duration} минут")
        if len(content.get("recommended_materials", [])) != 2:
            raise ValueError("Нужны два дополнительных материала")
        for item in content["recommended_materials"]:
            if item["type"] == "presentation":
                raise ValueError("Презентация обязательна отдельно")
            stage_index(content, item["type"])
        if stage_index(content, "presentation") != 1:
            raise ValueError("Назови презентацию в activity второго этапа сразу после введения")
    if kind == "quiz":
        for i, q in enumerate(content["questions"]):
            options = q["options"]
            answer = calculation(q["question"])
            values = [number(v) for v in options]
            if len(set(v.strip().lower() for v in options)) != len(options) or (
                answer is not None and (values.count(answer) != 1 or values[q["correct_index"]] != answer)
            ):
                raise ValueError(f"questions.{i}: проверь варианты и ключ")
    for field in ("cards", "slides", "sections", "items", "stages", "tasks"):
        for i, item in enumerate(content.get(field, [])):
            for text in item.get("fields", item).values():
                if isinstance(text, str) and text.count("=") == 1:
                    left, right = text.split("=")
                    answer = calculation(left)
                    actual = number(right.rstrip("."))
                    if answer is not None and actual is not None and answer != actual:
                        raise ValueError(f"{field}.{i}: неверное равенство")
