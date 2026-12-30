"""HTTP route for a database backup download.

    GET /api/backup -> the whole database as a file (signed-in users only). Changes nothing.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response

from .backup import snapshot_bytes
from .business import _today_ist
from .security import SHOP_AUTH

router = APIRouter(dependencies=[SHOP_AUTH])


@router.get("/api/backup")
def download_backup(request: Request) -> Response:
    filename = f"kirana-backup-{_today_ist().isoformat()}.db"
    return Response(
        content=snapshot_bytes(request.app.state.store),
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )