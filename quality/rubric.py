"""Versioned experimental rubric. Scores are estimates, not certified accuracy."""
VERSION = "1.0"
QUESTION_WEIGHTS = {
    "correctness": 20, "faithfulness": 15, "relevance": 15,
    "difficulty": 10, "clarity": 10, "explanation": 5,
    "distractor_quality": 5, "instruction_following": 5,
}
QUIZ_WEIGHTS = {"coverage": 10, "diversity": 5}
PASS_SCORE = 85
REVIEW_SCORE = 70
MIN_COVERAGE = 0.8
# A judge uses ordinal 0..4 scores. A 3 is satisfactory, not perfect.
REQUIRED_SCORE = 3


def weighted_score(scores, weights):
    """Map 0..4 ratings to the specified weights; no implicit missing scores."""
    if set(scores) != set(weights):
        raise ValueError("Missing or unexpected rubric criteria")
    for value in scores.values():
        if type(value) not in (int, float) or not 0 <= value <= 4:
            raise ValueError("Rating must be between 0 and 4")
    return sum(scores[key] / 4 * weight for key, weight in weights.items())
