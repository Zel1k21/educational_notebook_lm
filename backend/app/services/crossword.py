from jsonschema import Draft202012Validator, ValidationError


MAX_SIDE = 30
MAX_WORDS = 20
DIRECTIONS = {"across": (0, 1), "down": (1, 0)}


def crossword_words_schema(word_count: int) -> dict:
    if type(word_count) is not int or not 2 <= word_count <= MAX_WORDS:
        raise ValueError(f"Количество слов должно быть целым числом от 2 до {MAX_WORDS}")

    return {
        "type": "object",
        "required": ["entries"],
        "additionalProperties": False,
        "properties": {
            "entries": {
                "type": "array",
                "maxItems": word_count,
                "items": {
                    "type": "object",
                    "required": ["answer", "clue"],
                    "additionalProperties": False,
                    "properties": {
                        "answer": {
                            "type": "string",
                            "minLength": 2,
                            "maxLength": MAX_SIDE,
                            "pattern": r"^[А-ЯЁ]+(?![\s\S])",
                        },
                        "clue": {"type": "string", "pattern": r"\S"},
                    },
                },
            },
        },
    }


def _cells(start, direction, length):
    row, col = start
    dr, dc = DIRECTIONS[direction]
    return [(row + dr * offset, col + dc * offset) for offset in range(length)]


def _fits(answer, cells, direction, grid, occupied):
    dr, dc = DIRECTIONS[direction]
    first_row, first_col = cells[0]
    last_row, last_col = cells[-1]
    if (first_row - dr, first_col - dc) in grid or (last_row + dr, last_col + dc) in grid:
        return False

    for (row, col), letter in zip(cells, answer):
        pos = (row, col)
        if pos in grid:
            if pos in occupied[direction] or grid[pos] != letter:
                return False
        elif (row - dc, col - dr) in grid or (row + dc, col + dr) in grid:
            return False
    return True


def _find_position(answer, grid, occupied):
    top = min(row for row, col in grid)
    bottom = max(row for row, col in grid)
    left = min(col for row, col in grid)
    right = max(col for row, col in grid)
    best = None
    best_score = (0, 0)

    for direction, (dr, dc) in DIRECTIONS.items():
        for (row, col), shared_letter in grid.items():
            if (row, col) in occupied[direction]:
                continue
            for offset, letter in enumerate(answer):
                if letter != shared_letter:
                    continue

                start = (row - dr * offset, col - dc * offset)
                cells = _cells(start, direction, len(answer))
                height = max(bottom, cells[-1][0]) - min(top, start[0]) + 1
                width = max(right, cells[-1][1]) - min(left, start[1]) + 1
                if height > MAX_SIDE or width > MAX_SIDE:
                    continue
                if not _fits(answer, cells, direction, grid, occupied):
                    continue

                intersections = sum(cell in grid for cell in cells)
                score = (intersections, -height * width)
                if score > best_score:
                    best_score = score
                    best = (start, direction)
    return best


def _place_entries(entries):
    grid = {}
    occupied = {direction: set() for direction in DIRECTIONS}
    placed = []
    remaining = list(entries)

    while remaining:
        deferred = []
        for answer, clue in remaining:
            position = _find_position(answer, grid, occupied) if grid else ((0, 0), "across")
            if position is None:
                deferred.append((answer, clue))
                continue

            start, direction = position
            cells = _cells(start, direction, len(answer))
            grid.update(zip(cells, answer))
            occupied[direction].update(cells)
            placed.append((start, direction, answer, clue))

        if len(deferred) == len(remaining):
            break
        remaining = deferred
    return grid, placed


def build_crossword(content: dict, word_count: int) -> dict:
    try:
        Draft202012Validator(crossword_words_schema(word_count)).validate(content)
    except ValidationError as error:
        raise ValueError(f"Модель вернула неверный список слов: {error.message}") from error

    entries = {}
    for entry in content["entries"]:
        entries.setdefault(entry["answer"], entry["clue"].strip())
    words = sorted(entries.items(), key=lambda entry: -len(entry[0]))

    grid = {}
    placed = []
    for index, word in enumerate(words):
        candidate = [word, *words[:index], *words[index + 1:]]
        candidate_grid, candidate_placed = _place_entries(candidate)
        if len(candidate_placed) > len(placed):
            grid, placed = candidate_grid, candidate_placed
        if len(placed) == len(words):
            break

    if len(placed) < 2:
        raise ValueError("Из материала не удалось подобрать два слова с пересечением")

    top = min(row for row, col in grid)
    bottom = max(row for row, col in grid)
    left = min(col for row, col in grid)
    right = max(col for row, col in grid)
    rows = [
        "".join(grid.get((row, col), "#") for col in range(left, right + 1))
        for row in range(top, bottom + 1)
    ]
    numbers = {start: number for number, start in enumerate(sorted({item[0] for item in placed}), 1)}
    clues = [
        {
            "number": numbers[start],
            "direction": direction,
            "row": start[0] - top,
            "col": start[1] - left,
            "clue": clue,
            "answer": answer,
        }
        for start, direction, answer, clue in sorted(placed)
    ]
    return {"grid": rows, "clues": clues}