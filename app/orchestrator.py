"""Automated Director -> Rules -> Narration roleplay routing."""

from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .contracts import ContractError, VALIDATORS
from .llm import ChatCompletionsClient


class RouterError(RuntimeError):
    """The requested session transition cannot be performed."""


PROMPT_FILES = {
    "director": "Director_AI.md",
    "rules": "Rules_AI.md",
    "narration": "Narration_AI.md",
}


class RoleplayRouter:
    def __init__(
        self,
        project_dir: Path,
        client: ChatCompletionsClient | Any | None = None,
        data_dir: Path | None = None,
    ) -> None:
        self.project_dir = project_dir
        self.client = client or ChatCompletionsClient()
        self.data_dir = data_dir or project_dir / "data"
        self.session_dir = self.data_dir / "sessions"
        self.log_dir = self.data_dir / "logs"
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.prompts = {
            agent: (project_dir / filename).read_text(encoding="utf-8")
            for agent, filename in PROMPT_FILES.items()
        }
        self._lock = threading.RLock()

    def start_session(self, initial_state: str) -> dict[str, Any]:
        if not initial_state.strip():
            raise RouterError("Initial world or session state is required.")
        session = {
            "id": str(uuid.uuid4()),
            "created_at": _utc_now(),
            "updated_at": _utc_now(),
            "phase": "starting",
            "initial_state": initial_state,
            "npcs": [],
            "locations": [],
            "threat_clocks": [],
            "director_intent": "",
            "pending_rules_prompt": None,
            "visible_messages": [],
            "histories": {"director": [], "rules": [], "narration": []},
        }
        with self._lock:
            first_director = self._invoke(
                session,
                "director",
                {
                    "input_type": "session_start",
                    "current_world_state": initial_state,
                    "active_threat_clocks": [],
                },
            )
            self._store_director_update(session, first_director)
            rules_output = self._invoke(
                session,
                "rules",
                {
                    "input_type": "session_start_director_intent",
                    "director_intent": session["director_intent"],
                },
            )
            response = self._consume_rules_output(session, rules_output)
            self._save(session)
            return response

    def submit_action(self, session_id: str, action: str) -> dict[str, Any]:
        if not action.strip():
            raise RouterError("Enter an action before continuing.")
        with self._lock:
            session = self._load(session_id)
            if session["phase"] != "awaiting_action":
                raise RouterError("The game is waiting for requested input, not a new action.")
            output = self._invoke(
                session,
                "rules",
                {
                    "input_type": "player_action",
                    "player_action": action,
                    "director_intent": session["director_intent"],
                },
            )
            response = self._consume_rules_output(session, output)
            self._save(session)
            return response

    def submit_roll(self, session_id: str, roll_result: str) -> dict[str, Any]:
        if not roll_result.strip():
            raise RouterError("Enter the requested result before continuing.")
        with self._lock:
            session = self._load(session_id)
            if session["phase"] != "awaiting_rules_input":
                raise RouterError("No Rules Agent input is currently pending.")
            output = self._invoke(
                session,
                "rules",
                {"input_type": "player_response_to_rules_prompt", "player_response": roll_result},
            )
            response = self._consume_rules_output(session, output)
            self._save(session)
            return response

    def public_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            return self._public(self._load(session_id))

    def debug_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            return self._load(session_id)

    def _consume_rules_output(self, session: dict[str, Any], output: dict[str, Any]) -> dict[str, Any]:
        event = output["event_block"]
        if event["type"] == "dice_prompt":
            session["phase"] = "awaiting_rules_input"
            session["pending_rules_prompt"] = event
            session["visible_messages"].append(
                {"kind": "prompt", "text": _prompt_text(event["content"]), "at": _utc_now()}
            )
            return self._public(session)
        narration = self._invoke(
            session,
            "narration",
            {"input_type": "resolved_rules_event", "event_block": event},
        )
        text = narration["narration"]
        if text:
            session["visible_messages"].append({"kind": "narration", "text": text, "at": _utc_now()})
        director_output = self._invoke(
            session,
            "director",
            {
                "input_type": "resolved_event_update",
                "current_world_state": {
                    "npcs": session["npcs"],
                    "locations": session["locations"],
                },
                "active_threat_clocks": session["threat_clocks"],
                "last_resolved_event_block": event,
                "narrative_signal": narration["narrative_signal"],
            },
        )
        self._store_director_update(session, director_output)
        session["pending_rules_prompt"] = None
        session["phase"] = "awaiting_action"
        return self._public(session)

    def _invoke(self, session: dict[str, Any], agent: str, payload: dict[str, Any]) -> dict[str, Any]:
        content = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        history = session["histories"][agent]
        user_message = {"role": "user", "content": content}
        messages = [{"role": "system", "content": self.prompts[agent]}, *history, user_message]
        raw = self.client.complete(agent, messages)
        self._log_raw(session["id"], agent, raw, retry=False)
        try:
            parsed = VALIDATORS[agent](raw)
            history.extend([user_message, {"role": "assistant", "content": raw}])
            return parsed
        except ContractError as exc:
            repair_message = {
                "role": "user",
                "content": (
                    "Your preceding response is invalid JSON for your mandatory output schema. "
                    f"Validation error: {exc}. Return only a corrected JSON serialization of the "
                    "same response, following the output schema in your system instructions exactly. "
                    "Do not add, remove, or alter any gameplay decision or result."
                ),
            }
            retry_messages = [
                *messages,
                {"role": "assistant", "content": raw},
                repair_message,
            ]
            repaired_raw = self.client.complete(agent, retry_messages)
            self._log_raw(session["id"], agent, repaired_raw, retry=True)
            try:
                parsed = VALIDATORS[agent](repaired_raw)
            except ContractError as retry_exc:
                raise RouterError(f"{agent.title()} Agent returned invalid JSON after retry: {retry_exc}") from retry_exc
            history.extend(
                [
                    user_message,
                    {"role": "assistant", "content": raw},
                    repair_message,
                    {"role": "assistant", "content": repaired_raw},
                ]
            )
            return parsed

    def _store_director_update(self, session: dict[str, Any], output: dict[str, Any]) -> None:
        session["npcs"] = _merge_updates(session["npcs"], output["npcs"])
        session["locations"] = _merge_updates(session["locations"], output["locations"])
        session["threat_clocks"] = output["threatClocks"]
        session["director_intent"] = output["directorIntent"]

    def _public(self, session: dict[str, Any]) -> dict[str, Any]:
        result = {
            "session_id": session["id"],
            "phase": session["phase"],
            "messages": session["visible_messages"],
        }
        if session["phase"] == "awaiting_rules_input" and session["pending_rules_prompt"]:
            result["input_prompt"] = _prompt_text(session["pending_rules_prompt"]["content"])
        return result

    def _save(self, session: dict[str, Any]) -> None:
        session["updated_at"] = _utc_now()
        path = self.session_dir / f"{session['id']}.json"
        path.write_text(json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load(self, session_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"[0-9a-f-]{36}", session_id):
            raise RouterError("Invalid session identifier.")
        path = self.session_dir / f"{session_id}.json"
        if not path.exists():
            raise RouterError("Session not found.")
        return json.loads(path.read_text(encoding="utf-8"))

    def _log_raw(self, session_id: str, agent: str, raw: str, retry: bool) -> None:
        entry = {"at": _utc_now(), "agent": agent, "retry": retry, "raw": raw}
        path = self.log_dir / f"{session_id}.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _prompt_text(content: dict[str, Any]) -> str:
    for key in ("prompt", "message", "question", "text", "roll_prompt"):
        value = content.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return json.dumps(content, ensure_ascii=False)


def _merge_updates(existing: list[Any], updates: list[Any]) -> list[Any]:
    merged = list(existing)
    for update in updates:
        identity = _entity_identity(update)
        if identity is None:
            if update not in merged:
                merged.append(update)
            continue
        replacement_index = next(
            (index for index, item in enumerate(merged) if _entity_identity(item) == identity),
            None,
        )
        if replacement_index is None:
            merged.append(update)
        else:
            merged[replacement_index] = update
    return merged


def _entity_identity(entity: Any) -> str | None:
    if not isinstance(entity, dict):
        return None
    for key in ("Identifier", "identifier", "id", "Name", "name"):
        value = entity.get(key)
        if isinstance(value, str) and value:
            return f"{key.lower()}:{value}"
    return None
