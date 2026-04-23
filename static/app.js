const chatLog = document.getElementById("chatLog");
const chatInput = document.getElementById("chatInput");
const sendBtn = document.getElementById("sendBtn");
const clearBtn = document.getElementById("clearBtn");
const authBtn = document.getElementById("authBtn");
const listBtn = document.getElementById("listBtn");
const transcriptBox = document.getElementById("transcriptBox");
const micBtn = document.getElementById("micBtn");
const stopMicBtn = document.getElementById("stopMicBtn");
const sendTranscriptBtn = document.getElementById("sendTranscriptBtn");
const eventForm = document.getElementById("eventForm");
const eventStatus = document.getElementById("eventStatus");

function addMessage(role, text) {
  const bubble = document.createElement("div");
  bubble.className = `message ${role}`;
  bubble.textContent = text;
  chatLog.appendChild(bubble);
  chatLog.scrollTop = chatLog.scrollHeight;
}

async function sendChat(message) {
  addMessage("user", message);
  chatInput.value = "";
  const resp = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message })
  });
  const data = await resp.json();
  if (data.reply) {
    addMessage("assistant", data.reply);
  } else {
    addMessage("assistant", data.error || "Error talking to Jarvis.");
  }
}

sendBtn.addEventListener("click", () => {
  const msg = chatInput.value.trim();
  if (msg) {
    sendChat(msg);
  }
});

chatInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    const msg = chatInput.value.trim();
    if (msg) {
      sendChat(msg);
    }
  }
});

clearBtn.addEventListener("click", () => {
  chatLog.innerHTML = "";
});

authBtn.addEventListener("click", () => {
  window.location.href = "/auth/google";
});

listBtn.addEventListener("click", async () => {
  const resp = await fetch("/api/calendar/list");
  if (resp.status === 401) {
    addMessage("assistant", "Authorize Calendar first.");
    return;
  }
  const events = await resp.json();
  if (!events.length) {
    addMessage("assistant", "No upcoming events found.");
    return;
  }
  const lines = events.map((event) => {
    const start = event.start?.dateTime || event.start?.date || "";
    return `${event.summary || "Untitled"} at ${start}`;
  });
  addMessage("assistant", `Upcoming events:\n${lines.join("\n")}`);
});

let recognition;
let recognizing = false;

function setupSpeech() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition) {
    transcriptBox.textContent = "Speech recognition is not supported in this browser.";
    micBtn.disabled = true;
    stopMicBtn.disabled = true;
    return;
  }
  recognition = new SpeechRecognition();
  recognition.continuous = true;
  recognition.interimResults = true;
  recognition.lang = "en-US";

  recognition.onresult = (event) => {
    let text = "";
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      text += event.results[i][0].transcript;
    }
    transcriptBox.textContent = text.trim();
  };

  recognition.onend = () => {
    recognizing = false;
  };
}

micBtn.addEventListener("click", () => {
  if (!recognition || recognizing) {
    return;
  }
  recognition.start();
  recognizing = true;
});

stopMicBtn.addEventListener("click", () => {
  if (recognition && recognizing) {
    recognition.stop();
  }
});

sendTranscriptBtn.addEventListener("click", () => {
  const text = transcriptBox.textContent.trim();
  if (text) {
    sendChat(text);
  }
});

eventForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const formData = new FormData(eventForm);
  const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  const payload = {
    title: formData.get("title"),
    date: formData.get("date"),
    time: formData.get("time"),
    duration_minutes: Number(formData.get("duration")),
    attendees: String(formData.get("attendees") || "")
      .split(",")
      .map((email) => email.trim())
      .filter(Boolean),
    description: formData.get("description"),
    time_zone: timeZone
  };

  eventStatus.textContent = "Creating event...";
  const resp = await fetch("/api/calendar/create", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });

  if (resp.status === 401) {
    eventStatus.textContent = "Authorize Calendar first.";
    return;
  }

  if (!resp.ok) {
    eventStatus.textContent = "Could not create event. Check details.";
    return;
  }

  const data = await resp.json();
  eventStatus.textContent = `Created: ${data.summary || "Untitled"}`;
  eventForm.reset();
});

setupSpeech();
