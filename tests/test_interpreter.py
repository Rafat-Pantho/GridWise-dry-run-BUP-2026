from __future__ import annotations

import json
from typing import Any

import pytest

from app.directive_interpretation.interpreter import (
    GeminiDirectiveInterpreter,
    InterpretationContext,
)
from app.llm.exceptions import LLMMalformedResponseError, LLMValidationError
from app.llm.parser import parse_interpretations


class FakeTextGenerationClient:
    def __init__(self, output: str) -> None:
        self.output = output
        self.calls: list[dict[str, Any]] = []

    async def generate_text(self, prompt: str, *, system_instruction=None) -> str:
        self.calls.append(
            {"prompt": prompt, "system_instruction": system_instruction}
        )
        return self.output


def encoded_output(entries: list[dict[str, Any]]) -> str:
    return json.dumps({"directive_interpretation": entries})


@pytest.mark.asyncio
async def test_interpreter_validates_and_preserves_input_order():
    notes = ["first note", "second note", "third note"]
    entries = [
        {
            "note_index": index,
            "applies": False,
            "directive_type": "no_op",
            "structured_adjustment": None,
            "explanation": f"note {index} is irrelevant",
        }
        for index in range(len(notes))
    ]
    fake = FakeTextGenerationClient(encoded_output(entries))
    interpreter = GeminiDirectiveInterpreter(fake)

    results = await interpreter.interpret(
        notes, InterpretationContext(battery_capacity_kwh=200)
    )

    assert [entry.note_index for entry in results] == [0, 1, 2]
    assert [entry.explanation for entry in results] == [
        "note 0 is irrelevant",
        "note 1 is irrelevant",
        "note 2 is irrelevant",
    ]
    assert len(fake.calls) == 1
    assert '"first note", "second note", "third note"' in fake.calls[0]["prompt"]
    assert fake.calls[0]["system_instruction"]


@pytest.mark.asyncio
async def test_interpreter_passes_raw_output_through_guardrails():
    entries = [
        {
            "note_index": 0,
            "applies": True,
            "directive_type": "no_charge_window",
            "structured_adjustment": {"hours": [4, 2, 4]},
            "explanation": "charging unavailable",
        }
    ]
    interpreter = GeminiDirectiveInterpreter(FakeTextGenerationClient(encoded_output(entries)))

    results = await interpreter.interpret(
        ["charger unavailable"],
        InterpretationContext(battery_capacity_kwh=200),
    )

    assert results[0].directive_type == "no_charge_window"
    assert results[0].structured_adjustment.hours == [2, 4]


@pytest.mark.asyncio
async def test_interpreter_rejects_wrong_index_without_reordering():
    entries = [
        {
            "note_index": 1,
            "applies": False,
            "directive_type": "no_op",
            "structured_adjustment": None,
            "explanation": "irrelevant",
        }
    ]
    interpreter = GeminiDirectiveInterpreter(FakeTextGenerationClient(encoded_output(entries)))

    with pytest.raises(LLMValidationError):
        await interpreter.interpret(
            ["note"], InterpretationContext(battery_capacity_kwh=100)
        )


@pytest.mark.asyncio
async def test_interpreter_rejects_missing_interpretation_not_no_op():
    interpreter = GeminiDirectiveInterpreter(
        FakeTextGenerationClient('{"directive_interpretation":[]}')
    )

    with pytest.raises(LLMValidationError):
        await interpreter.interpret(
            ["note"], InterpretationContext(battery_capacity_kwh=100)
        )


@pytest.mark.asyncio
async def test_interpreter_rejects_invalid_directive_type():
    entries = [
        {
            "note_index": 0,
            "applies": True,
            "directive_type": "unsupported_action",
            "structured_adjustment": {"hours": [1]},
            "explanation": "invalid",
        }
    ]
    interpreter = GeminiDirectiveInterpreter(FakeTextGenerationClient(encoded_output(entries)))

    with pytest.raises(LLMValidationError):
        await interpreter.interpret(
            ["note"], InterpretationContext(battery_capacity_kwh=100)
        )


@pytest.mark.asyncio
async def test_interpreter_rejects_reserve_above_scenario_battery_capacity():
    entries = [
        {
            "note_index": 0,
            "applies": True,
            "directive_type": "minimum_battery_reserve",
            "structured_adjustment": {
                "hours": [18],
                "minimum_energy_kwh": 150,
            },
            "explanation": "reserve",
        }
    ]
    interpreter = GeminiDirectiveInterpreter(FakeTextGenerationClient(encoded_output(entries)))

    with pytest.raises(LLMValidationError):
        await interpreter.interpret(
            ["note"], InterpretationContext(battery_capacity_kwh=100)
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("notes", [[], [" ", "valid"], ["1", "2", "3", "4"]])
async def test_interpreter_rejects_invalid_note_count_or_empty_notes(notes):
    fake = FakeTextGenerationClient("should not be called")
    interpreter = GeminiDirectiveInterpreter(fake)

    with pytest.raises(LLMValidationError):
        await interpreter.interpret(
            notes, InterpretationContext(battery_capacity_kwh=100)
        )
    assert fake.calls == []


@pytest.mark.parametrize(
    "text, exception",
    [
        ("not json", LLMMalformedResponseError),
        ("[]", LLMValidationError),
        ('{"wrong_key": []}', LLMValidationError),
        ('{"directive_interpretation": ["not object"]}', LLMValidationError),
    ],
)
def test_parser_rejects_invalid_json_and_envelopes(text, exception):
    with pytest.raises(exception):
        parse_interpretations(text)


def test_parser_extracts_json_even_if_provider_wraps_fenced_json():
    text = '```json\n{"directive_interpretation": []}\n```'
    assert parse_interpretations(text) == []


@pytest.mark.asyncio
async def test_all_public_case_interpretations_pass_integration_guardrails(sample_cases):
    for case in sample_cases:
        expected = case["expected_output"]["directive_interpretation"]
        fake = FakeTextGenerationClient(encoded_output(expected))
        interpreter = GeminiDirectiveInterpreter(fake)
        result = await interpreter.interpret(
            case["input"]["operator_notes"],
            InterpretationContext(
                battery_capacity_kwh=case["input"]["battery"]["capacity_kwh"]
            ),
        )
        assert len(result) == len(case["input"]["operator_notes"])
        assert [item.note_index for item in result] == list(range(len(result)))
