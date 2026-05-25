# D&D Roleplay Agent Router

This project runs the supplied Director, Rules, and Narration prompt files as separate agents and automatically routes their JSON outputs through a small local browser UI. The prompt files are loaded unchanged at runtime:

- `Director_AI.md`
- `Rules_AI.md`
- `Narration_AI.md`

## Routing

At session start, the router sends the entered initial state to Director, stores its canonical updates and intent, then sends that intent to Rules for the permitted opening event. During play, an action and current intent go only to Rules. Dice prompts are shown to the player and returned only to Rules. Resolved Rules events go to Narration, whose visible narration is displayed while its narrative signal and the Rules event are passed to Director for the next update.

State is saved in `data/sessions/`. Raw model outputs, including repair attempts, are logged in `data/logs/`. The UI exposes internal state only through its optional debug panel.

## Configure And Run

The client uses an OpenAI-compatible Chat Completions endpoint.

```powershell
$env:LLM_BASE_URL = "https://api.openai.com/v1"
$env:OPENAI_API_KEY = "your-key"
$env:LLM_MODEL = "your-model"
python -m app.server --port 8000
```

Open `http://127.0.0.1:8000/`.

Optional per-agent model variables are `DIRECTOR_MODEL`, `RULES_MODEL`, and `NARRATION_MODEL`. `LLM_API_KEY` can be used instead of `OPENAI_API_KEY`.

## Validation

Each response is parsed and checked against the strict JSON output contract declared in its prompt. A malformed response triggers one follow-up request to that same agent for corrected JSON serialization of the same result, without modifying its prompt or introducing new gameplay decisions. A second invalid response is surfaced as an application error.

Run local tests with:

```powershell
python -m unittest -v
```
