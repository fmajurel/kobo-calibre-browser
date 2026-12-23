"""Écrans de la liseuse : pages HTML ordinaires, sans JavaScript."""
import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

import vignettes
from config import settings
from database import get_db
from repositories import book_repo, kobo_repo
from textes import resume_simple
from web import lien, numero_page, page

router = APIRouter(default_response_class=HTMLResponse)
log = logging.getLogger("uvicorn.error")


def _tri(request: Request, defaut: str) -> str:
    tri = request.query_params.get("tri", defaut)
    return tri if tri in kobo_repo.TRIS else defaut


@router.get("/")
@router.get("/books")
@router.get("/books/", include_in_schema=False)
def livres(request: Request):
    tri = _tri(request, "recent")
    with get_db() as conn:
        liste = kobo_repo.lister(conn, numero_page(request), settings.books_per_page, tri)
    return page(
        request, "liste.html", onglet="livres", titre="Livres", liste=liste, tri=tri,
        base="/books", params={"tri": tri if tri != "recent" else ""},
    )


@router.get("/search")
@router.get("/search/", include_in_schema=False)
def recherche(request: Request, q: str = ""):
    q = " ".join(q.split())[:100]
    tri = _tri(request, "titre")
    liste = None
    if q:
        with get_db() as conn:
            liste = kobo_repo.lister(
                conn, numero_page(request), settings.books_per_page, tri, recherche=q
            )
    return page(
        request, "recherche.html", onglet="recherche", titre="Recherche", liste=liste, q=q,
        base="/search", params={"q": q, "tri": tri if tri != "titre" else ""},
    )


def _index(request: Request, sorte: str, titre: str, base: str):
    with get_db() as conn:
        entrees = kobo_repo.index(conn, sorte)
    lettres = list(dict.fromkeys(e.lettre for e in entrees))
    lettre = request.query_params.get("lettre", "").upper()[:1]
    if lettre in lettres:
        entrees = [e for e in entrees if e.lettre == lettre]
    else:
        lettre = ""
    return page(
        request, "index.html", onglet=base[1:], titre=titre, base=base, lettre=lettre,
        # Peu de séries : la grille des lettres n'apporterait rien
        lettres=lettres if sorte != "serie" else [],
        liste=kobo_repo.decouper(entrees, numero_page(request), settings.index_per_page),
        params={"lettre": lettre},
    )


def _livres_de(request: Request, sorte: str, base: str, id_: int):
    with get_db() as conn:
        nom = kobo_repo.nom_entree(conn, sorte, id_)
        if nom is None:
            raise HTTPException(404)
        liste = kobo_repo.lister(
            conn, numero_page(request), settings.books_per_page,
            "serie" if sorte == "serie" else "titre", filtre=sorte, valeur=id_,
        )
    return page(
        request, "liste.html", onglet=base[1:], titre=nom, liste=liste, tri=None,
        base=lien(f"{base}/{id_}"), params={},
    )


@router.get("/authors")
@router.get("/authors/", include_in_schema=False)
def auteurs(request: Request):
    return _index(request, "auteur", "Auteurs", "/authors")


@router.get("/authors/{id_}")
def auteur(request: Request, id_: int):
    return _livres_de(request, "auteur", "/authors", id_)


@router.get("/tags")
@router.get("/tags/", include_in_schema=False)
def genres(request: Request):
    return _index(request, "genre", "Genres", "/tags")


@router.get("/tags/{id_}")
def genre(request: Request, id_: int):
    return _livres_de(request, "genre", "/tags", id_)


@router.get("/series")
@router.get("/series/", include_in_schema=False)
def series(request: Request):
    return _index(request, "serie", "Séries", "/series")


@router.get("/series/{id_}")
def serie(request: Request, id_: int):
    return _livres_de(request, "serie", "/series", id_)


@router.get("/books/{book_id}")
def fiche(request: Request, book_id: int):
    with get_db() as conn:
        livre = book_repo.get_book_by_id(conn, book_id)
        if not livre:
            raise HTTPException(404)
        modifie = conn.execute(
            "SELECT last_modified FROM books WHERE id = ?", (book_id,)
        ).fetchone()[0]
    ordre = {f: i for i, f in enumerate(kobo_repo.PRIORITE)}
    return page(
        request, "fiche.html", onglet="", titre=livre.title, livre=livre,
        formats=sorted(livre.formats, key=lambda f: (ordre.get(f.format, 9), f.format)),
        tome=kobo_repo.numero(livre.series_index),
        image=vignettes.nom(book_id, modifie, "m"),
        resume=resume_simple(livre.comment),
    )


@router.get("/diag")
def diagnostic(request: Request):
    agent = request.headers.get("user-agent", "")[:300]
    log.info("diag user-agent=%r", agent)
    return page(request, "diag.html", onglet="", titre="Diagnostic", agent=agent)
