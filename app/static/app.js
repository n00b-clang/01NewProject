const startForm = document.querySelector("#start-form");
const actionForm = document.querySelector("#action-form");
const rollForm = document.querySelector("#roll-form");
const startPanel = document.querySelector("#start-panel");
const playPanel = document.querySelector("#play-panel");
const story = document.querySelector("#story");
const statusLine = document.querySelector("#status");
const rollLabel = document.querySelector("#roll-label");
const debugPanel = document.querySelector("#debug-panel");
const debugOutput = document.querySelector("#debug-output");
let sessionId = null;
let renderedMessages = 0;

async function call(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.error || "Request failed.");
  }
  return payload;
}

function setBusy(message) {
  statusLine.textContent = message;
  document.querySelectorAll("button").forEach((button) => {
    button.disabled = Boolean(message);
  });
}

function render(state) {
  sessionId = state.session_id;
  for (const message of state.messages.slice(renderedMessages)) {
    const block = document.createElement("article");
    block.className = `message ${message.kind}`;
    block.textContent = message.text;
    story.append(block);
  }
  renderedMessages = state.messages.length;
  actionForm.classList.toggle("hidden", state.phase !== "awaiting_action");
  rollForm.classList.toggle("hidden", state.phase !== "awaiting_rules_input");
  if (state.phase === "awaiting_rules_input") {
    rollLabel.textContent = state.input_prompt || "Provide the requested input";
    document.querySelector("#roll-result").focus();
  } else {
    document.querySelector("#action").focus();
  }
}

startForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  setBusy("Starting session...");
  try {
    const state = await call("/api/sessions", {
      method: "POST",
      body: JSON.stringify({ initial_state: document.querySelector("#initial-state").value }),
    });
    startPanel.classList.add("hidden");
    playPanel.classList.remove("hidden");
    document.querySelector("h1").textContent = "Your adventure";
    render(state);
  } catch (error) {
    statusLine.textContent = error.message;
  } finally {
    setBusy("");
  }
});

actionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  setBusy("Resolving action...");
  try {
    const input = document.querySelector("#action");
    const state = await call(`/api/sessions/${sessionId}/action`, {
      method: "POST",
      body: JSON.stringify({ action: input.value }),
    });
    input.value = "";
    render(state);
  } catch (error) {
    statusLine.textContent = error.message;
  } finally {
    setBusy("");
  }
});

rollForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  setBusy("Applying result...");
  try {
    const input = document.querySelector("#roll-result");
    const state = await call(`/api/sessions/${sessionId}/roll`, {
      method: "POST",
      body: JSON.stringify({ roll_result: input.value }),
    });
    input.value = "";
    render(state);
  } catch (error) {
    statusLine.textContent = error.message;
  } finally {
    setBusy("");
  }
});

document.querySelector("#refresh-debug").addEventListener("click", async () => {
  if (!sessionId) return;
  try {
    const state = await call(`/api/sessions/${sessionId}/debug`);
    debugOutput.textContent = JSON.stringify(state, null, 2);
  } catch (error) {
    debugOutput.textContent = error.message;
  }
});

debugPanel.addEventListener("toggle", () => {
  if (debugPanel.open) {
    document.querySelector("#refresh-debug").click();
  }
});
