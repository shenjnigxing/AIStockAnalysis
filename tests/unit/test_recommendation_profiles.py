from recommendation_core.profiles import (
    PROFILE_SPECS,
    UNAVAILABLE_PROFILES,
    _surge_penalty,
)


def test_preference_profiles_include_medium_term_and_pullback_options():
    keys = {profile["key"] for profile in PROFILE_SPECS}
    assert "tech_growth_trend" in keys
    assert "trend_pullback" in keys
    assert "low_vol_defensive" in keys
    assert "volume_breakout" in keys


def test_recent_surge_is_penalized_to_avoid_chasing():
    penalty, notes = _surge_penalty(
        return_5d=18.0,
        return_20d=34.0,
        distance_ma20=17.0,
        sensitivity=1.0,
    )
    assert penalty > 15.0
    assert any("避免追高" in note for note in notes)
    assert any("短期过热" in note for note in notes)


def test_normal_price_action_does_not_receive_surge_penalty():
    penalty, notes = _surge_penalty(
        return_5d=3.0,
        return_20d=9.0,
        distance_ma20=4.0,
        sensitivity=1.0,
    )
    assert penalty == 0.0
    assert notes == []


def test_data_dependent_profiles_are_explicitly_unavailable():
    keys = {profile["key"] for profile in UNAVAILABLE_PROFILES}
    assert keys == {"sector_rotation", "event_driven"}
    assert all(profile["required_data"] for profile in UNAVAILABLE_PROFILES)
