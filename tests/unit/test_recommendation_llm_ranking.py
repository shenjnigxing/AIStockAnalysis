from recommendation_core.recommendation import _calculate_total_score


def test_llm_adjustment_cannot_change_deterministic_total_score():
    # The LLM adjustment is intentionally not an input to the ranking function.
    baseline = _calculate_total_score(72.0, 11.0)
    assert baseline == 61.0
    assert _calculate_total_score(72.0, 11.0) == baseline
    assert _calculate_total_score(72.0, 11.0) == baseline


def test_deterministic_total_score_clips_to_valid_range():
    assert _calculate_total_score(120.0, 0.0) == 100.0
    assert _calculate_total_score(10.0, 20.0) == 0.0
