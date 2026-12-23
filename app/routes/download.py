from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from database import get_db
from repositories import book_repo
from textes import content_disposition, nom_fichier
from web import extension

router = APIRouter()

# Formats autorisés. KEPUB : même type MIME qu'EPUB, comme calibre-web et
# send2ereader ; c'est l'extension .kepub.epub qui le distingue.
_MIME_TYPES = {
    "epub": "application/epub+zip",
    "original_epub": "application/epub+zip",
    "kepub": "application/epub+zip",
    "mobi": "application/x-mobipocket-ebook",
    "azw3": "application/vnd.amazon.ebook",
    "pdf": "application/pdf",
    "txt": "text/plain",
    "rtf": "application/rtf",
    "lit": "application/x-ms-reader",
    "lrf": "application/x-sony-bbeb",
}


@router.get("/{book_id}/{fmt}")
@router.get("/{book_id}/{fmt}/{nom}")
def download(book_id: int, fmt: str, nom: str = ""):
    """`nom` n'est pas utilisé : il donne seulement une URL finissant par le nom du fichier."""
    fmt = fmt.lower()
    if fmt not in _MIME_TYPES:
        raise HTTPException(404, "Format non proposé")

    with get_db() as conn:
        livre = conn.execute("SELECT title FROM books WHERE id = ?", (book_id,)).fetchone()
        chemin = book_repo.get_book_file_path(conn, book_id, fmt) if livre else None
    if not chemin:
        raise HTTPException(404, "Fichier introuvable pour ce livre")

    ascii_, unicode_ = nom_fichier(livre["title"], f"livre-{book_id}")
    return FileResponse(
        chemin,
        media_type=_MIME_TYPES[fmt],
        headers={
            "Content-Disposition": content_disposition(ascii_, unicode_, extension(fmt)),
            # Cloudflare garderait sinon une copie des .pdf, hors connexion
            "Cache-Control": "private, no-cache",
        },
    )
