# Kirana Voice Stock

[![CI](https://github.com/Komerishetty-Revanth/kirana-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Komerishetty-Revanth/kirana-agent/actions/workflows/ci.yml)

**A voice-first inventory assistant for Indian neighborhood stores.**

Kirana Voice Stock helps shop staff record stock changes, check what is on hand,
and prepare distributor orders from one chat-style workspace. It supports
English, Hindi, and Telugu, with voice and typed input. Every stock or order
change is shown for review and requires an explicit confirmation before it is
saved.

## What the app looks like

The workspace combines a conversational assistant with inventory and shop
management views:

| View | What you can do |
| --- | --- |
| **Assistant** | Ask to check, add, remove, or receive stock; prepare a low-stock order; use speech or type a request. |
| **Stock** | Browse the tracked products, quantities, reorder levels, stock chart, and change history. |
| **Orders** | Review confirmed orders grouped by distributor and open a pre-filled WhatsApp message to review and send yourself. |
| **Shop setup** | Add distributors; create product groups such as Dairy or Cold Drinks; set group defaults and product-specific supplier choices. |

The assistant asks for missing or unclear details instead of guessing. While
offline, it keeps the user's words for later delivery; it never confirms an
action automatically.

## How a change is protected

```mermaid
flowchart LR
    U[Speak or type] --> A[Assistant interprets request]
    A --> P[Review proposed change]
    P -->|Edit or cancel| P
    P -->|Confirm| S[API saves change]
    S --> D[(SQLite inventory)]
```

Parsing a request does not alter stock. Confirmed stock updates are saved with
their movement history, and stock cannot go below zero. Orders are recorded
only after confirmation; sending a distributor message remains a separate,
manual step in WhatsApp.

## Start the app

### Requirements

- Git
- Docker Desktop on Windows/macOS, or Docker Engine with Compose v2 on Linux

From a terminal, run this single copy-paste command:

```powershell
git clone https://github.com/Komerishetty-Revanth/kirana-agent.git; cd kirana-agent; docker compose up --build
```

Then open:

- **App:** <http://localhost:5173>
- **API health:** <http://localhost:8000/api/health>
- **API documentation:** <http://localhost:8000/docs>

The app and API use separate local URLs. Host ports bind to localhost by
default. Shop data persists in the Docker volume named `kirana-data`.

To stop the app without removing data, run `docker compose down` from the
project folder. **Do not** run `docker compose down -v` unless you intend to
delete the saved database.

## Verify the code

GitHub Actions runs the backend tests, frontend tests, frontend production
build, and Docker image builds for pushes and pull requests.

To run the checks locally without Docker:

```sh
cd backend
python -m pip install -r requirements.txt
python -m pytest -q
cd ../frontend
npm ci
npm test
npm run build
```

## Technology

- **Frontend:** React, Vite, Vitest, and React Testing Library
- **Backend:** FastAPI and SQLite
- **Packaging:** Docker Compose; Nginx serves the built frontend
- **Languages:** English, Hindi, and Telugu

## Project structure

```text
backend/
  app/lang.py       language vocabulary and prompts
  app/parser.py     voice/text request parsing
  app/store.py      SQLite inventory, orders, and confirmation rules
  app/main.py       FastAPI endpoints
  tests/            API, parser, and store tests
frontend/
  src/App.jsx       assistant, stock, orders, and setup views
  src/styles.css    application layout and styling
docker-compose.yml  local frontend and backend services
DEPLOY.md           setup, backup, troubleshooting, and product vocabulary
```

## Configuration and safety

The default Compose setup is for local evaluation. The API does not include
user authentication, so do not expose it directly to the internet or an
untrusted network. A real shared deployment needs authentication, HTTPS, and
appropriate access controls. See [DEPLOY.md](DEPLOY.md) for local development,
data backup, troubleshooting, and adding product names.