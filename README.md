# Kirana Voice Stock

A voice-first inventory and distributor-ordering app for Indian general stores.
It supports English, Hindi, and Telugu. Stock and order changes are previewed
and only saved after the user confirms.

## Run with Docker

Requirements: Git and Docker Desktop (Windows/macOS) or Docker Engine with
Compose v2 (Linux).

From a terminal, clone the repository and start both services with one
copy-paste command:

```powershell
git clone https://github.com/Komerishetty-Revanth/kirana-agent.git; cd kirana-agent; docker compose up --build
```

Open the frontend at <http://localhost:5173>. The API health check and docs are
at <http://localhost:8000/api/health> and <http://localhost:8000/docs>.
Container data persists in the named `kirana-data` volume. Stop the app with
`docker compose down`; avoid `docker compose down -v` unless you intend to
delete the saved data.

For subsequent starts, run `docker compose up --build` from the project folder.
The host ports bind to localhost by default. Do not expose the unauthenticated
API publicly; a public deployment needs authentication and HTTPS.

## Verify without Docker

```sh
cd backend
python -m pip install -r requirements.txt
python -m pytest -q
cd ../frontend
npm ci
npm test
npm run build
```

See [DEPLOY.md](DEPLOY.md) for local development, data backup, troubleshooting,
and adding product names. GitHub Actions runs backend tests, frontend tests and
builds, and Docker image builds on pushes and pull requests.