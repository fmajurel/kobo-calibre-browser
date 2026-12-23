"""Gabarits et petits outils communs aux pages HTML."""
import hashlib
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import Request
from fastapi.templating import Jinja2Templates

from textes import nom_fichier
from vignettes import TAILLES

templates = Jinja2Templates(directory="templates")


def lien(base: str, **params) -> str:
    """URL avec ses paramètres encodés ; les valeurs vides sont omises."""
    utiles = {k: v for k, v in params.items() if v not in (None, "")}
    return f"{base}?{urlencode(utiles)}" if utiles else base


def taille_fichier(octets: int | None) -> str:
    octets = octets or 0
    if octets < 1024 * 1024:
        return f"{max(1, round(octets / 1024))} Ko"
    mo = octets / 1024 / 1024
    return f"{mo:.0f} Mo" if mo >= 10 else f"{mo:.1f} Mo".replace(".", ",")


def extension(fmt: str) -> str:
    fmt = fmt.lower()
    # Le firmware Kobo reconnaît un KEPUB à la double extension .kepub.epub
    return {"kepub": "kepub.epub", "original_epub": "epub"}.get(fmt, fmt)


def lien_fichier(book_id: int, titre: str, fmt: str) -> str:
    """Le nom figure aussi dans l'URL, au cas où la liseuse ignorerait l'en-tête."""
    nom = nom_fichier(titre, f"livre-{book_id}")[0].replace(" ", "_")
    return f"/download/{book_id}/{fmt.lower()}/{quote(nom)}.{extension(fmt)}"


def numero_page(request: Request) -> int:
    try:
        return max(1, min(int(request.query_params.get("page", "1")), 100000))
    except ValueError:
        return 1


templates.env.globals.update(
    lien=lien,
    lien_fichier=lien_fichier,
    vignette=TAILLES,
    css_version=hashlib.sha1(Path("static/css/eink.css").read_bytes()).hexdigest()[:8],
)
templates.env.filters["taille"] = taille_fichier


def page(request: Request, gabarit: str, status_code: int = 200, **contexte):
    return templates.TemplateResponse(
        request, gabarit, contexte, status_code=status_code,
        headers={"Cache-Control": "private, no-cache"},
    )
