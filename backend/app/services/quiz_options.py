import re
from random import shuffle


POSITION_REFERENCE = re.compile(
    r"\b(?:вариант\w*|ответ\w*|пункт\w*)\s+(?:[а-яa-z0-9]\b|выше\b|ниже\b)"
    r"|\b(?:все|всё|оба|обе|ни один|ни одна)\s+(?:из\s+)?"
    r"(?:вышеперечислен\w*|перечислен\w*|указан\w*|вариант\w*|ответ\w*)"
    r"|\b[абвгa-d]\s+(?:и|или)\s+[абвгa-d]\b",
    re.IGNORECASE,
)


def balance_answer_positions(content: dict) -> None:
    available_positions: dict[int, list[int]] = {}

    for question in content["questions"]:
        options = question["options"]
        if any(POSITION_REFERENCE.search(text) for text in [question["question"], *options]):
            continue

        size = len(options)
        positions = available_positions.setdefault(size, [])
        if not positions:
            positions.extend(range(size))
            shuffle(positions)

        current = question["correct_index"]
        target = positions.pop()
        options[current], options[target] = options[target], options[current]
        question["correct_index"] = target
