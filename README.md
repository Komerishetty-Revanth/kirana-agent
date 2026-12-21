# Kirana Voice Stock

[![CI](https://github.com/Komerishetty-Revanth/kirana-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Komerishetty-Revanth/kirana-agent/actions/workflows/ci.yml)

**A voice-first inventory and shop-accounts assistant for Indian neighborhood stores.**

Kirana Voice Stock helps shop staff record stock changes, check what is on hand,
prepare distributor orders, record bills, track customer credit (Khata), and
see what is owed to distributors, from one chat-style workspace. It supports
English, Hindi, and Telugu, with voice and typed input. Every stock, order,
bill, payment, or supplier payment is shown for review and needs an explicit
confirmation before it is saved.

## What the app does

| Area                       | What you can do                                                                                                             | Where   |
| -------------------------- | --------------------------------------------------------------------------------------------------------------------------- | ------- |
| **Assistant**        | Ask to check, add, remove, or receive stock; prepare a low-stock order; use speech or type a request.                       | Web app |
| **Stock**            | Browse products, quantities, reorder levels, the stock chart, and change history.                                           | Web app |
| **Orders**           | Review orders grouped by distributor and open a pre-filled WhatsApp message to send yourself.                               | Web app |
| **Shop setup**       | Add distributors; create product groups such as Dairy or Cold Drinks; set supplier defaults.                                | Web app |
| **Prices and costs** | Set selling prices and cost prices per product.                                                                             | API     |
| **Product settings** | Product aliases (for example "dudh" for milk), unit conversions (1 bag = 25 kg), and expiry dates.                          | API     |
| **Bills and Khata**  | Price a bill, take cash, UPI, or credit, keep a customer's running balance, and record Khata payments.                      | API     |
| **Supplier dues**    | See what is owed to each distributor from confirmed orders and record payments to them.                                     | API     |
| **Reports**          | Day summary, gross profit (marked as an estimate when some costs are missing), top-selling products, and slow-moving stock. | API     |

The web screens for billing, Khata, supplier dues, and reports are not built
yet. Until they are, use the API documentation at `/docs` or the endpoints
listed below.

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
    S --> D[(SQLite data)]
```

Parsing a request or proposing a bill does not change anything. A confirmed
change runs in one database transaction, so either all of it is saved or none
of it is. Stock never goes below zero. Money is stored in whole paise, so
totals do not drift from rounding. A customer's balance and a supplier's due
are calculated from the saved records, not stored as a separate number.

Sending a distributor message remains a separate, manual step in WhatsApp.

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

To stop the app without removing data, run `docker compose down` from the
project folder. **Do not** run `docker compose down -v` unless you intend to
delete the saved database.

## Shop access code

The API can be protected with a shop access code. When `KIRANA_API_TOKEN` is
set, every `/api` route except `/api/health` requires the header
`Authorization: Bearer <code>`.

```powershell
$env:KIRANA_API_TOKEN = "choose-a-long-random-code"
docker compose up --build
```

If `KIRANA_API_TOKEN` is not set, the API runs in open mode and logs a warning
at startup. Open mode is fine for a single computer on local evaluation only.

**Important:** the frontend is a browser app, so the same code is compiled into
the web bundle. Anyone who can open the web app can read it. The code keeps
casual access out of the API, but it is not a secret from people who can use
the app. A real shared deployment needs user accounts and HTTPS.

Requests with a body larger than 64 KiB are refused with status 413. Change the
limit with `KIRANA_MAX_BODY_BYTES`. The limit is checked on the
`Content-Length` header only.

## Main API endpoints

All endpoints are under `/api` and need the shop access code when it is set.

| Purpose                                                | Method and path                                                                                                                  |
| ------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------- |
| Voice or text request                                  | `POST /api/voice`                                                                                                              |
| Confirm, edit, or cancel a stock action                | `POST /api/actions/{id}/confirm`, `/edit`, `/cancel`                                                                       |
| Stock and history                                      | `GET /api/stock`, `GET /api/stock/history`, `POST /api/stock/adjust`, `GET /api/stock/low`                               |
| Orders                                                 | `GET /api/orders/suggest`, `GET /api/orders`                                                                                 |
| Prices and costs                                       | `GET`/`POST /api/prices`, `POST /api/costs`                                                                                |
| Aliases and units                                      | `GET`/`POST /api/aliases`, `GET`/`POST /api/unit-conversions`                                                            |
| Expiry                                                 | `POST /api/expiry`, `GET /api/expiry/soon?days=7`                                                                            |
| Customers and Khata                                    | `GET`/`POST /api/customers`, `GET /api/customers/{id}/statement`, `POST /api/khata/payments`                             |
| Bills                                                  | `POST /api/bills` (proposes a bill)                                                                                            |
| Confirm or cancel a bill, payment, or supplier payment | `POST /api/business/actions/{id}/confirm`, `/cancel`                                                                         |
| Sales                                                  | `GET /api/sales`, `GET /api/sales/summary?day=YYYY-MM-DD`                                                                    |
| Supplier dues                                          | `GET /api/supplier-dues`, `POST /api/supplier-payments`                                                                      |
| Reports                                                | `GET /api/reports/profit`, `GET /api/reports/top-products`, `GET /api/reports/slow-moving`                                 |
| Shop setup                                             | `GET`/`POST /api/distributors`, `GET`/`POST /api/categories`, `GET`/`POST /api/products`, `PUT /api/products/{id}` |
| Saved progress                                         | `GET`/`PUT`/`DELETE /api/progress/{user_id}/{step}`                                                                        |

Money in the API is in rupees (for example `25.50`). Replies return money in
paise (for example `2550`) and as text where the reply is spoken or shown.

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

The backend suite currently has 144 tests. The frontend suite has 15.

## Technology

- **Frontend:** React, Vite, Vitest, and React Testing Library
- **Backend:** FastAPI and SQLite
- **Packaging:** Docker Compose; Nginx serves the built frontend
- **Languages:** English, Hindi, and Telugu

## Project structure

```text
backend/
  app/lang.py             language vocabulary and prompts
  app/parser.py           voice/text request parsing
  app/store.py            inventory, orders, aliases, units, expiry, confirmations
  app/business.py         prices, costs, bills, Khata, supplier dues, reports (paise)
  app/security.py         shop access code and request size limit
  app/main.py             stock, order, and setup endpoints
  app/routes_business.py  bill, Khata, supplier, and report endpoints
  tests/                  API, parser, store, security, business, and inventory tests
frontend/
  src/App.jsx             assistant, stock, orders, and setup views
  src/api.js              API calls and the access-code header
  src/copy.js             English, Hindi, and Telugu text
docker-compose.yml        local frontend and backend services
DEPLOY.md                 setup, backup, troubleshooting, and product vocabulary
```

## Configuration

| Variable                  | Where                      | Purpose                                                  |
| ------------------------- | -------------------------- | -------------------------------------------------------- |
| `KIRANA_API_TOKEN`      | backend and frontend build | Shop access code. Leave unset only for local evaluation. |
| `KIRANA_DB`             | backend                    | Database file path. Compose uses `/data/kirana.db`.    |
| `KIRANA_MAX_BODY_BYTES` | backend                    | Largest accepted request body. Default 65536.            |
| `VITE_API_URL`          | frontend build             | Where the browser finds the API.                         |

## Safety limits

The default setup is for local evaluation. Before any shared use:

- Set `KIRANA_API_TOKEN`, and understand that it is visible to anyone who can open the web app.
- Serve the app over HTTPS and put it behind a network you control.
- Add user accounts. The access code is not a user login.
- Back up the database regularly. See [DEPLOY.md](DEPLOY.md).

Known gaps: the audit log of confirmed and cancelled actions, backup and
restore tooling, and duplicate-request protection on confirm are not built yet.
Gross profit is only an estimate for products without a cost price.

See [DEPLOY.md](DEPLOY.md) for local development, data backup, troubleshooting,
and adding product names.
