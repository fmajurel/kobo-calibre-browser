from pathlib import Path

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse

import vignettes
from config import settings
from database import get_db
from repositories import book_repo

router = APIRouter()

_PLACEHOLDER = Path("static/img/no-cover.svg")
# « private » : ces images sont derrière la connexion
_CACHE_HEADER = "private, max-age=3600"
_CACHE_LONG = "private, max-age=31536000, immutable"
_CACHE_COURT = "private, max-age=300"


@router.get("/covers/{book_id}")
def cover(book_id: int):
    """Couverture d'origine, utilisée par la version mobile /app."""
    with get_db() as conn:
        cover_path = book_repo.get_book_cover_path(conn, book_id)
    if cover_path:
        return FileResponse(
            cover_path, media_type="image/jpeg", headers={"Cache-Control": _CACHE_HEADER}
        )
    return FileResponse(
        _PLACEHOLDER, media_type="image/svg+xml", headers={"Cache-Control": _CACHE_HEADER}
    )


@router.get("/vignettes/{fichier}")
def vignette(fichier: str):
    demande = vignettes.analyser(fichier)
    if not demande:
        raise HTTPException(404)

    # Cas normal : le fichier est sur le SSD, ni base ni bibliothèque à ouvrir
    chemin = settings.thumbs_path / fichier
    if chemin.exists():
        return FileResponse(chemin, media_type="image/jpeg", headers={"Cache-Control": _CACHE_LONG})

    book_id, taille = demande
    with get_db() as conn:
        livre = conn.execute(
            "SELECT path, last_modified, has_cover FROM books WHERE id = ?", (book_id,)
        ).fetchone()
    if livre and livre["has_cover"]:
        chemin = vignettes.generer(book_id, livre["path"], livre["last_modified"], taille)
        if chemin:
            # Ancienne URL après une modification du livre : pas de cache long
            cache = _CACHE_LONG if chemin.name == fichier else _CACHE_COURT
            return FileResponse(chemin, media_type="image/jpeg", headers={"Cache-Control": cache})
    return Response(
        vignettes.neutre(taille), media_type="image/jpeg", headers={"Cache-Control": _CACHE_COURT}
    )
