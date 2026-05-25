from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.orchestrator import RoleplayRouter


PROJECT_DIR = Path(__file__).resolve().parent.parent


def encoded(value: dict) -> str:
    return json.dumps(value)


def director(intent: str, clocks: list | None = None) -> str:
    return encoded({"npcs": [], "locations": [], "directorIntent": intent, "threatClocks": clocks or []})


def rules(kind: str, content: dict, needs_input: bool = False) -> str:
    return encoded(
        {
            "event_block": {
                "type": kind,
                "content": content,
                "state_changes": {},
                "requires_player_input": needs_input,
            }
        }
    )


def narration(text: str) -> str:
    return encoded(
        {
            "narration": text,
            "narrative_signal": {
                "tone": "unease",
                "tension": "increased",
                "focus": ["door"],
                "momentum": "forward",
            },
        }
    )


class StubClient:
    def __init__(self, outputs: list[tuple[str, str]]) -> None:
        self.outputs = list(outputs)
        self.calls: list[tuple[str, list[dict[str, str]]]] = []

    def complete(self, agent: str, messages: list[dict[str, str]]) -> str:
        self.calls.append((agent, messages))
        expected, output = self.outputs.pop(0)
        if expected != agent:
            raise AssertionError(f"Expected {expected}, received {agent}")
        return output


class OrchestratorTests(unittest.TestCase):
    def test_routes_initial_event_action_prompt_and_roll_resolution(self) -> None:
        client = StubClient(
            [
                ("director", director("A sealed door blocks the way.")),
                ("rules", rules("exploration", {"event": "arrival"})),
                ("narration", narration("A sealed door waits at the far end of the chamber.")),
                ("director", director("The lock draws attention.")),
                ("rules", rules("dice_prompt", {"prompt": "Roll Dexterity (Thieves' Tools)."}, True)),
                ("rules", rules("turn_resolution", {"outcome": "success"})),
                ("narration", narration("The lock gives with a soft click.")),
                ("director", director("Footsteps approach beyond the door.")),
            ]
        )
        with tempfile.TemporaryDirectory() as temporary:
            router = RoleplayRouter(PROJECT_DIR, client=client, data_dir=Path(temporary))
            started = router.start_session("The hero stands before a sealed door.")
            self.assertEqual(started["phase"], "awaiting_action")
            self.assertIn("sealed door waits", started["messages"][0]["text"])

            prompted = router.submit_action(started["session_id"], "I pick the lock.")
            self.assertEqual(prompted["phase"], "awaiting_rules_input")
            self.assertEqual(prompted["input_prompt"], "Roll Dexterity (Thieves' Tools).")

            resolved = router.submit_roll(started["session_id"], "17")
            self.assertEqual(resolved["phase"], "awaiting_action")
            self.assertIn("soft click", resolved["messages"][-1]["text"])
            debug = router.debug_session(started["session_id"])
            self.assertEqual(debug["director_intent"], "Footsteps approach beyond the door.")
            self.assertFalse(client.outputs)

    def test_invalid_json_gets_one_schema_repair_attempt(self) -> None:
        corrected = rules("dice_prompt", {"prompt": "Roll initiative."}, True)
        client = StubClient(
            [
                ("director", director("An enemy threatens.")),
                ("rules", "not-json"),
                ("rules", corrected),
            ]
        )
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            router = RoleplayRouter(PROJECT_DIR, client=client, data_dir=data_dir)
            started = router.start_session("An enemy is nearby.")
            self.assertEqual(started["phase"], "awaiting_rules_input")
            retry_messages = client.calls[2][1]
            self.assertIn("invalid JSON", retry_messages[-1]["content"])
            lines = (data_dir / "logs" / f"{started['session_id']}.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 3)
            self.assertTrue(json.loads(lines[-1])["retry"])


if __name__ == "__main__":
    unittest.main()
