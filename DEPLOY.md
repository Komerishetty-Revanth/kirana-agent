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

3. Start the frontend in another terminal:

   ```powershell
   cd frontend
   npm install
   $env:VITE_API_URL = "http://127.0.0.1:8000"
   npm run dev
   ```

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
- In VS Code, open **View → Problems** (`Ctrl+Shift+M`) and the browser developer
  tools Console/Network tab for frontend errors.

## Docker

Run `docker compose up --build` from the repository root. Compose builds and
starts both services; the backend waits for its health check before the
frontend starts. Both containers run as non-root users and drop Linux
capabilities. Host ports bind to `127.0.0.1` by default, keeping this
unauthenticated local setup off the network:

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
VITE_API_URL=https://api.example.com
CORS_ORIGINS=https://app.example.com
FRONTEND_PORT=5173
BACKEND_PORT=8000
```

Rebuild after changing `VITE_API_URL`; it is embedded into the frontend bundle
at image-build time. `CORS_ORIGINS` is read by the backend at startup. Put both
services behind HTTPS and add authentication before exposing them beyond the
local machine. The API does not provide user authentication.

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

## Product groups and distributors

The chat is the normal way to add or receive products. For example, say or type
`add 20 packets of milk`, review the item and quantity, then Confirm. A new
product is added to the catalogue only when that stock change is confirmed; you
do not need to register everyday products in Setup first.

Use **Shop setup** for supplier relationships:

1. Add each distributor once.
2. Create groups such as Dairy, Cold drinks or Chocolates and choose a default
   distributor for each group.
3. Assign products to a group. Products inherit that group's distributor.
4. If one product has other supplier choices, select multiple alternatives and
   set its preferred distributor. Confirm the settings. Orders use the product's
   preferred distributor, or its group default when no override is selected.

Existing product-level distributor assignments are preserved when the database
opens with the updated app.

## Add real product names

Edit `backend/app/lang.py`:

1. Add the shop's canonical product name to `PRODUCT_SYNONYMS`.
2. Add Telugu, Hindi and romanised speech variants to the product's list.
3. Add any local number, unit or intent variants to `NUMBER_WORDS`, `UNIT_ALIASES`
   or `INTENT_KEYWORDS`.
4. Add phrases to `backend/tests/test_parser.py` and run `python -m pytest -q`.
