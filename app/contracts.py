"""Validation for the JSON contracts declared by the agent prompt files."""

from __future__ import annotations

import json
from typing import Any


class ContractError(ValueError):
    """Raised when an agent returns output outside its declared contract."""


def parse_json(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ContractError(f"invalid JSON: {exc.msg}") from exc


def _object(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ContractError(f"{name} must be a JSON object")
    return value


def _exact_keys(value: dict[str, Any], required: set[str], name: str) -> None:
    missing = required - value.keys()
    extra = value.keys() - required
    if missing or extra:
        pieces = []
        if missing:
            pieces.append(f"missing {sorted(missing)}")
        if extra:
            pieces.append(f"extra {sorted(extra)}")
        raise ContractError(f"{name} has {' and '.join(pieces)}")


def validate_director(raw: str) -> dict[str, Any]:
    output = _object(parse_json(raw), "Director output")
    _exact_keys(output, {"npcs", "locations", "directorIntent", "threatClocks"}, "Director output")
    for field in ("npcs", "locations", "threatClocks"):
        if not isinstance(output[field], list):
            raise ContractError(f"Director {field} must be an array")
    if not isinstance(output["directorIntent"], str):
        raise ContractError("Director directorIntent must be a string")
    return output


def validate_rules(raw: str) -> dict[str, Any]:
    output = _object(parse_json(raw), "Rules output")
    _exact_keys(output, {"event_block"}, "Rules output")
    block = _object(output["event_block"], "Rules event_block")
    required = {"type", "content", "state_changes", "requires_player_input"}
    _exact_keys(block, required, "Rules event_block")
    if block["type"] not in {"exploration", "combat", "turn_resolution", "dice_prompt"}:
        raise ContractError("Rules event_block.type is not an allowed value")
    if not isinstance(block["content"], dict):
        raise ContractError("Rules event_block.content must be an object")
    if not isinstance(block["state_changes"], dict):
        raise ContractError("Rules event_block.state_changes must be an object")
    if not isinstance(block["requires_player_input"], bool):
        raise ContractError("Rules event_block.requires_player_input must be boolean")
    return output


def validate_narration(raw: str) -> dict[str, Any]:
    output = _object(parse_json(raw), "Narration output")
    _exact_keys(output, {"narration", "narrative_signal"}, "Narration output")
    if not isinstance(output["narration"], str):
        raise ContractError("Narration narration must be a string")
    signal = _object(output["narrative_signal"], "Narration narrative_signal")
    _exact_keys(signal, {"tone", "tension", "focus", "momentum"}, "Narration narrative_signal")
    for field in ("tone", "tension", "momentum"):
        if not isinstance(signal[field], str):
            raise ContractError(f"Narration narrative_signal.{field} must be a string")
    if not isinstance(signal["focus"], list):
        raise ContractError("Narration narrative_signal.focus must be an array")
    return output


VALIDATORS = {
    "director": validate_director,
    "rules": validate_rules,
    "narration": validate_narration,
}
