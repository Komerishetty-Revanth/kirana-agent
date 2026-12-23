# Deploy Kirana Voice Stock

## Requirements

- Python 3.12 or newer
- Node.js 20.19+ or 22.12+
- Docker Desktop (optional, for the Docker deployment)

## Local development

1. Create and activate the backend environment:

   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python -m pytest -q
   ```
2. Start the API:

   ```powershell
   uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

   To load demo products and distributors first, run `python -m app.seed` from
   `backend/`. It is safe to run more than once.
3. Start the frontend in another terminal:

   ```powershell
   cd frontend
   npm install
   $env:VITE_API_URL = "http://127.0.0.1:8000"
   npm run dev
   ```

   If the API has a shop token set, also set `$env:VITE_API_TOKEN` to the same
   value before `npm run dev`.
4. Open the **frontend** at `http://localhost:5173`. The **backend API** is
   separate at `http://127.0.0.1:8000`; its documentation is
   `http://127.0.0.1:8000/docs` and its health check is
   `http://127.0.0.1:8000/api/health`. The API root identifies the service; it
   is not the inventory UI.
5. To run frontend tests or build the installable/offline app:

   ```powershell
   cd frontend
   npm test
   npm run build
   ```

## Troubleshooting while running

- Keep the API and frontend commands in separate terminals. Their startup errors
  and request logs appear in those terminals.
- Check API health with `curl.exe http://127.0.0.1:8000/api/health`.
- Run backend tests with `backend\.venv\Scripts\python.exe -m pytest -q`.
- Run frontend tests with `npm test`; run `npm run build` to check the production build.
- If the app says the shop access code is missing or wrong, the frontend's
  `VITE_API_TOKEN` does not match the API's `KIRANA_API_TOKEN`. Set both to the
  same value and rebuild the frontend.
- In VS Code, open **View → Problems** (`Ctrl+Shift+M`) and the browser developer
  tools Console/Network tab for frontend errors.

## Shop access token

The API can require a shared shop code on every route except `/api/health` and
the root page. Generate a long value and put it in a root `.env` file:

```powershell
# Windows PowerShell
-join ((1..64) | ForEach-Object { '{0:x}' -f (Get-Random -Maximum 16) })
```

```sh
# macOS or Linux
openssl rand -hex 32
```

```dotenv
KIRANA_API_TOKEN=paste-the-generated-value-here
```

Docker Compose passes this value to the backend and, at build time, to the
frontend as `VITE_API_TOKEN`. When you change it, rebuild with
`docker compose up --build`. Leave it empty for open local mode, which only the
Compose default of `127.0.0.1` keeps off the network.

The token is a single shared shop code. It is not a per-user login, and the
frontend bundle contains it, so anyone who can load the app can read it. Treat
it as a gate against strangers on the same network, not as a secret for
individual staff.

The API also refuses request bodies larger than 64 KiB. Set
`KIRANA_MAX_BODY_BYTES` to change this. The check looks at the declared size of
each request, so put a reverse proxy with its own size limit in front of the app
for remote use.

## Docker

Run `docker compose up --build` from the repository root. Compose builds and
starts both services; the backend waits for its health check before the
frontend starts. Both containers run as non-root users and drop Linux
capabilities. Host ports bind to `127.0.0.1` by default, keeping the app off
the network:

```powershell
docker compose up --build
```

- Frontend: `http://localhost:5173`
- API: `http://localhost:8000`
- API data: Docker volume `kirana-data`

To change local ports, set `FRONTEND_PORT` or `BACKEND_PORT` in a root `.env`
file. For remote deployment, configure `VITE_API_URL` to the browser-accessible
API URL and `CORS_ORIGINS` to the exact frontend origin:

```dotenv
KIRANA_API_TOKEN=paste-the-generated-value-here
VITE_API_URL=https://api.example.com
CORS_ORIGINS=https://app.example.com
FRONTEND_PORT=5173
BACKEND_PORT=8000
```

Rebuild after changing `VITE_API_URL` or `KIRANA_API_TOKEN`; both are embedded
into the frontend bundle at image-build time. `CORS_ORIGINS` is read by the
backend at startup. Put both services behind HTTPS before exposing them beyond
the local machine.

Stop without deleting data:

```powershell
docker compose down
```

## Backup kirana-data

With the containers stopped:

```powershell
docker run --rm -v kirana-data:/data -v "${PWD}:/backup" alpine tar czf /backup/kirana-data.tgz -C /data .
```

Restore:

```powershell
docker run --rm -v kirana-data:/data -v "${PWD}:/backup" alpine tar xzf /backup/kirana-data.tgz -C /data
```

Backups are manual for now. The app does not yet take scheduled backups.

## Sales, Khata and supplier dues

The Sales tab works the same way as the assistant: every bill, Khata payment,
and supplier payment is shown first, then saved only after Confirm.

- **Bills** can be cash, UPI, or credit. Credit needs a customer; the unpaid
  part is added to that customer's Khata.
- **Khata payments** are refused when they are more than the customer owes.
- **Supplier dues** are what the shop owes each distributor, from confirmed
  orders at their cost price, minus payments made. Items with no cost price
  make the due figure lower than the true amount, and the screen says so.
- **Profit** is revenue minus the cost price recorded on each bill line. When a
  line has no cost price, the report says the figure is an estimate.
- **Audit log:** every confirm and cancel, including failed attempts, is kept
  and readable at `GET /api/audit`. Records are never edited or deleted.

Prices, cost prices, other names for products, unit conversions (for example,
1 bag = 25 kg), and expiry dates are saved directly from the Sales tab's Prices
section. They do not change stock or money, so they have no confirm step.

Not yet built: voice for balances and supplier payments, morning and closing
summaries, reorder reminders, and scheduled backups.

## Add real product names

Edit `backend/app/lang.py`:

1. Add the shop's canonical product name to `PRODUCT_SYNONYMS`.
2. Add Telugu, Hindi and romanised speech variants to the product's list.
3. Add any local number, unit or intent variants to `NUMBER_WORDS`, `UNIT_ALIASES`
   or `INTENT_KEYWORDS`.
4. Add phrases to `backend/tests/test_parser.py` and run `python -m pytest -q`.

Other names can also be added from the Sales tab's Prices section without a code
change. They are stored in the database, so they survive a restart and need no
redeploy.

## Known limits before a real shop uses it

- Hindi and Telugu wording, and the words the voice recognises, need review by a
  native speaker and tests with real speech in a noisy shop.
- Speech recognition depends on the browser. Voice needs internet on the phone.
- Offline, the app keeps the words that were spoken or typed and sends them
  later. It never confirms anything on its own.
- The shop token is shared and visible in the frontend bundle. Per-person logins
  are not built.
- Backups are manual.
