"""Predicted cognitive demand (not empirical item difficulty)."""
LEVELS = ("easy", "medium", "hard")
BLOOM = ("remember", "understand", "apply", "analyze", "evaluate", "create")
HIGHER_ORDER_BLOOM = ("analyze", "evaluate", "create")


def difficulty_plan(count, difficulty):
    if type(count) is not int or not 1 <= count <= 50:
        raise ValueError("Question count must be 1..50")
    if difficulty in LEVELS:
        return [difficulty] * count
    if difficulty != "progressive":
        raise ValueError("Unknown difficulty")
    # Same position policy as the Week 6 LLM adapter.
    result = []
    for i in range(count):
        ratio = i / max(1, count - 1)
        result.append("easy" if ratio < 1 / 3 else "medium" if ratio < 2 / 3 else "hard")
    return result


def difficulty_rating(expected, actual):
    if actual not in LEVELS:
        return 0
    distance = abs(LEVELS.index(expected) - LEVELS.index(actual))
    return (4, 2, 0)[distance]


def difficulty_satisfied(expected, actual, bloom_level):
    """Accept exact match, or conceptual hard items already certified as higher-order Bloom."""
    if actual == expected:
        return True
    return (
        expected == "hard"
        and actual == "medium"
        and bloom_level in HIGHER_ORDER_BLOOM
    )
