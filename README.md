# Kirana Voice Stock

[![CI](https://github.com/Komerishetty-Revanth/kirana-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Komerishetty-Revanth/kirana-agent/actions/workflows/ci.yml)

**A voice-first inventory assistant for Indian neighborhood stores.**

Kirana Voice Stock helps shop staff record stock changes, check what is on hand,
prepare distributor orders, and keep simple sales and Khata (credit) records from
one chat-style workspace. It supports English, Hindi, and Telugu, with voice and
typed input. Every stock, order, bill, and payment change is shown for review and
requires an explicit confirmation before it is saved.

## What the app looks like

The workspace combines a conversational assistant with inventory, sales, and
shop management views:

| View                 | What you can do                                                                                                                                                                                                                                                               |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Assistant**  | Ask to check, add, remove, or receive stock; record a sale; prepare a low-stock order; use speech or type a request.                                                                                                                                                          |
| **Stock**      | Browse the tracked products, quantities, reorder levels, stock chart, and change history.                                                                                                                                                                                     |
| **Sales**      | Make a bill (cash, UPI, or credit), take a Khata payment, see supplier dues and pay them, and view today's totals, profit estimate, top sellers, slow movers, and products nearing expiry. Prices, cost prices, other names, unit conversions, and expiry dates are set here. |
| **Orders**     | Review confirmed orders grouped by distributor and open a pre-filled WhatsApp message to review and send yourself.                                                                                                                                                            |
| **Shop setup** | Add distributors; create product groups such as Dairy or Cold Drinks; set group defaults and product-specific supplier choices.                                                                                                                                               |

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

Parsing a request does not alter stock, money, or Khata balances. Confirmed
changes are saved with their history: stock movements, sales, Khata entries,
and supplier payments. Stock cannot go below zero. A bill that would take stock
below zero is rejected as a whole. Every confirm and cancel, including a failed
attempt, is written to an audit log. Orders are recorded only after
confirmation; sending a distributor message remains a separate, manual step in
WhatsApp.

## Start the app

### Requirements

- Git
- Docker Desktop on Windows/macOS, or Docker Engine with Compose v2 on Linux

From a terminal, run this single copy-paste command:

```powershell
git clone https://github.com/Komerishetty-Revanth/kirana-agent.git; cd kirana-agent; docker compose up --build
```

Then open:

- **App:** [http://localhost:5173](http://localhost:5173)
- **API health:** [http://localhost:8000/api/health](http://localhost:8000/api/health)
- **API documentation:** [http://localhost:8000/docs](http://localhost:8000/docs)

The app and API use separate local URLs. Host ports bind to localhost by
default. Shop data persists in the Docker volume named `kirana-data`.

To load demo products and distributors, run
`docker compose exec backend python -m app.seed`. Running it again adds nothing
that already exists.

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
  app/main.py            FastAPI endpoints for voice, stock, orders, setup
  app/store.py           SQLite inventory, orders, and confirmation rules
  app/business.py        bills, Khata, supplier dues, prices, costs, reports
  app/routes_business.py HTTP routes for the Sales and Khata features
  app/voice_business.py  voice for bills and Khata payments
  app/parser.py          voice/text request parsing for stock
  app/lang.py            language vocabulary and prompts
  app/audit.py           audit log of confirmed, cancelled, and failed actions
  app/security.py        shop token and request size limit
  app/seed.py            demo data (python -m app.seed)
  tests/                 API, parser, store, business, and audit tests
frontend/
  src/App.jsx            assistant, stock, orders, and setup views
  src/BusinessScreen.jsx Sales and Khata screen
  src/components.jsx     shared cards, bars, and steppers
  src/voice.js           speech, reply text, and offline queue
  src/api.js             API calls and error text
  src/copy.js            interface text in English, Hindi, and Telugu
  src/businessCopy.js    Sales screen text
  src/styles.css         application layout and styling
  src/business.css       Sales screen styling
docker-compose.yml       local frontend and backend services
DEPLOY.md                setup, backup, troubleshooting, and product vocabulary
```

## Configuration and safety

Set `KIRANA_API_TOKEN` to a long random value to require a shared shop access
code on every API route except `/api/health`. The frontend reads the same value
from `VITE_API_TOKEN` at build time. With the token unset, the API runs open,
which is only suitable on your own machine.

This is a single shared shop code, not a per-user login, and it is compiled into
the frontend bundle. Anyone who can load the app can read it. Use HTTPS in front
of the app before sharing it on any network. See [DEPLOY.md](DEPLOY.md) for
local development, the token, data backup, troubleshooting, and adding product
names.
