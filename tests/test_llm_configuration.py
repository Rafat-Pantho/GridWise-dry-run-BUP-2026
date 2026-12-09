from __future__ import annotations

from app.config import Settings
from app.llm.prompts import build_interpretation_prompt


def test_gemini_environment_variables_are_configurable(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "team-configured-model")
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "3.5")
    monkeypatch.setenv("GEMINI_MAX_RETRIES", "1")
    monkeypatch.setenv("GEMINI_MAX_OUTPUT_TOKENS", "512")
    monkeypatch.setenv("GEMINI_TEMPERATURE", "0.1")

    settings = Settings(_env_file=None)

    assert settings.gemini_model == "team-configured-model"
    assert settings.llm_timeout_seconds == 3.5
    assert settings.llm_max_retries == 1
    assert settings.gemini_max_output_tokens == 512
    assert settings.gemini_temperature == 0.1


def test_prompt_covers_all_supported_directives_and_normalization_rules():
    prompt = build_interpretation_prompt(
        ["Solar output falls by 80% from 1 PM to 3 PM."],
        battery_capacity_kwh=200,
    )

    for directive in (
        "solar_reduction",
        "minimum_battery_reserve",
        "no_charge_window",
        "no_discharge_window",
        "max_grid_window",
        "no_op",
    ):
        assert directive in prompt
    assert "80% reduction => 0.2" in prompt
    assert "1 PM to 3 PM => [13,14]" in prompt
    assert "JSON only" in prompt
    assert '"Solar output falls by 80% from 1 PM to 3 PM."' in prompt
