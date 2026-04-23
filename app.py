import datetime
import json
import os
import re
from typing import Any, Dict, List, Optional

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, request, send_from_directory, session
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build

load_dotenv()

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]

app = Flask(__name__, static_folder="static", static_url_path="")
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret")


@app.route("/")
def index() -> Any:
    return send_from_directory(app.static_folder, "index.html")


def _client_config() -> Dict[str, Any]:
    return {
        "web": {
            "client_id": os.environ.get("GOOGLE_CLIENT_ID", ""),
            "client_secret": os.environ.get("GOOGLE_CLIENT_SECRET", ""),
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [os.environ.get("GOOGLE_REDIRECT_URI", "")],
        }
    }


def _get_flow() -> Flow:
    flow = Flow.from_client_config(
        _client_config(),
        scopes=SCOPES,
        redirect_uri=os.environ.get("GOOGLE_REDIRECT_URI", ""),
    )
    return flow


def _creds_from_session() -> Optional[Credentials]:
    stored = session.get("credentials")
    if not stored:
        return None
    creds = Credentials.from_authorized_user_info(stored, SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        session["credentials"] = _creds_to_dict(creds)
    return creds


def _creds_to_dict(creds: Credentials) -> Dict[str, Any]:
    return {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": creds.scopes,
    }


def _calendar_service() -> Any:
    creds = _creds_from_session()
    if not creds:
        return None
    return build("calendar", "v3", credentials=creds)


def _gemini_request(prompt: str) -> str:
    api_key = os.environ.get("GOOGLE_API_KEY", "")
    if not api_key:
        return "Missing GOOGLE_API_KEY on the server."
    model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
    url = (
        "https://generativelanguage.googleapis.com/v1/"
        f"models/{model}:generateContent"
    )
    payload = {
        "contents": [
            {"role": "user", "parts": [{"text": prompt}]}
        ]
    }
    resp = requests.post(f"{url}?key={api_key}", json=payload, timeout=30)
    if resp.status_code != 200:
        detail = ""
        try:
            detail = resp.json().get("error", {}).get("message", "")
        except ValueError:
            detail = resp.text.strip()
        if detail:
            return f"Gemini error: {resp.status_code} ({detail})"
        return f"Gemini error: {resp.status_code}"
    data = resp.json()
    try:
        return data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError):
        return "Gemini response was empty."


def _gemini_list_models() -> Dict[str, Any]:
    api_key = os.environ.get("GOOGLE_API_KEY", "")
    if not api_key:
        return {"error": "missing_api_key"}
    url = "https://generativelanguage.googleapis.com/v1/models"
    resp = requests.get(f"{url}?key={api_key}", timeout=30)
    try:
        data = resp.json()
    except ValueError:
        data = {"error": "invalid_response", "status": resp.status_code}
    if resp.status_code != 200:
        data["status"] = resp.status_code
    return data


def _extract_json(text: str) -> Optional[Dict[str, Any]]:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def _extract_event_details(user_text: str) -> Optional[Dict[str, Any]]:
    prompt = (
        "Extract meeting details as JSON only. "
        "Required keys: title, date, time, duration_minutes. "
        "Optional keys: attendees, description, location, time_zone. "
        "Use 24h time like 14:30. If missing, return null. "
        f"Text: {user_text}"
    )
    response = _gemini_request(prompt)
    return _extract_json(response)


def _event_payload(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    title = data.get("title")
    date = data.get("date")
    time_str = data.get("time")
    duration = data.get("duration_minutes")
    time_zone = data.get("time_zone") or "UTC"

    if not title or not date or not time_str or not duration:
        return None
    start_iso = f"{date}T{time_str}:00"
    try:
        start_dt = datetime.datetime.fromisoformat(start_iso)
    except ValueError:
        return None
    end_dt = start_dt + datetime.timedelta(minutes=int(duration))

    event = {
        "summary": title,
        "description": data.get("description", ""),
        "location": data.get("location", ""),
        "start": {"dateTime": start_dt.isoformat(), "timeZone": time_zone},
        "end": {"dateTime": end_dt.isoformat(), "timeZone": time_zone},
    }
    attendees = data.get("attendees") or []
    if attendees:
        event["attendees"] = [{"email": email} for email in attendees]
    return event


@app.route("/auth/google")
def auth_google() -> Any:
    flow = _get_flow()
    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    session["state"] = state
    return redirect(auth_url)


@app.route("/oauth2/callback")
def oauth_callback() -> Any:
    state = session.get("state")
    flow = _get_flow()
    flow.fetch_token(authorization_response=request.url)
    creds = flow.credentials
    session["credentials"] = _creds_to_dict(creds)
    return redirect("/?auth=success")


@app.route("/api/calendar/list", methods=["GET"])
def list_events() -> Any:
    service = _calendar_service()
    if not service:
        return jsonify({"error": "not_authorized"}), 401
    now = datetime.datetime.utcnow().isoformat() + "Z"
    events_result = (
        service.events()
        .list(
            calendarId="primary",
            timeMin=now,
            maxResults=10,
            singleEvents=True,
            orderBy="startTime",
        )
        .execute()
    )
    return jsonify(events_result.get("items", []))


@app.route("/api/calendar/create", methods=["POST"])
def create_event() -> Any:
    service = _calendar_service()
    if not service:
        return jsonify({"error": "not_authorized"}), 401
    data = request.json or {}
    event = _event_payload(data)
    if not event:
        return jsonify({"error": "invalid_event"}), 400
    created = service.events().insert(calendarId="primary", body=event).execute()
    return jsonify(created)


@app.route("/api/chat", methods=["POST"])
def chat() -> Any:
    payload = request.json or {}
    message = (payload.get("message") or "").strip()
    if not message:
        return jsonify({"error": "empty_message"}), 400

    history: List[Dict[str, str]] = session.get("chat_history", [])
    history.append({"role": "user", "content": message})

    response_text = ""
    lowered = message.lower()

    if any(phrase in lowered for phrase in ["list events", "calendar", "what's on", "upcoming"]):
        service = _calendar_service()
        if not service:
            response_text = "Please authorize Calendar first using the button."
        else:
            now = datetime.datetime.utcnow().isoformat() + "Z"
            events = (
                service.events()
                .list(
                    calendarId="primary",
                    timeMin=now,
                    maxResults=5,
                    singleEvents=True,
                    orderBy="startTime",
                )
                .execute()
                .get("items", [])
            )
            if not events:
                response_text = "No upcoming events found."
            else:
                lines = ["Upcoming events:"]
                for event in events:
                    start = event.get("start", {}).get("dateTime", "")
                    summary = event.get("summary", "(no title)")
                    lines.append(f"- {summary} at {start}")
                response_text = "\n".join(lines)
    elif any(word in lowered for word in ["create event", "schedule", "set up", "meeting"]):
        details = _extract_event_details(message)
        if not details:
            response_text = "I could not parse the event details. Try again with date and time."
        else:
            service = _calendar_service()
            if not service:
                response_text = "Authorize Calendar first, then ask me to create the event again."
            else:
                event = _event_payload(details)
                if not event:
                    response_text = "Event details look incomplete. Please include date, time, and duration."
                else:
                    created = (
                        service.events().insert(calendarId="primary", body=event).execute()
                    )
                    response_text = f"Created event: {created.get('summary', 'Untitled')}"
    elif lowered.startswith("search ") or "search for" in lowered:
        prompt = (
            "Answer as a helpful assistant. Note: you do not have live web access. "
            f"Question: {message}"
        )
        response_text = _gemini_request(prompt)
        response_text = f"(Model-based, not live web search)\n{response_text}"
    else:
        prompt = (
            "You are Jarvis-like assistant. Be concise and actionable. "
            f"User: {message}"
        )
        response_text = _gemini_request(prompt)

    history.append({"role": "assistant", "content": response_text})
    session["chat_history"] = history[-20:]
    return jsonify({"reply": response_text})


@app.route("/api/gemini/models", methods=["GET"])
def gemini_models() -> Any:
    return jsonify(_gemini_list_models())


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
