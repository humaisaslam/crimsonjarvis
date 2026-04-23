Crimson Jarvis

Standalone Flask web app that uses the free Gemini API plus Google Calendar OAuth for event creation and scheduling.

Setup

1) Create a virtual environment and install dependencies.
2) Copy .env.example to .env and fill values.
3) Run the app.

Run

- Windows PowerShell:
  - python -m venv .venv
  - .\.venv\Scripts\Activate.ps1
  - pip install -r requirements.txt
  - $env:FLASK_APP = "app.py"
  - $env:FLASK_ENV = "development"
  - python app.py

Notes

- The app uses the Google AI Studio API key for Gemini.
- Calendar access is limited to event read/write.
- Live transcription uses the browser Web Speech API.
