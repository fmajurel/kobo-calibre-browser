"""
Lectures pour les écrans de la liseuse. La bibliothèque est petite : on charge
les lignes utiles et on trie en Python, pour bien classer accents et articles.
"""
import sqlite3
from dataclasses import dataclass, field

import vignettes
from textes import cle_tri, initiale, plier

# Formats proposés en un geste depuis les listes, par ordre de préférence
PRIORITE = ("KEPUB", "EPUB", "PDF", "MOBI")

TRIS = ("recent", "titre", "auteur")


@dataclass
class Livre:
    id: int
    titre: str
    auteurs: str
    serie: str
    vignette: str
    format: str | None = None
    taille: int = 0


@dataclass
class PageListe:
    elements: list
    page: int
    pages: int
    total: int


@dataclass
class Entree:
    id: int
    nom: str
    nombre: int
    cle: str
    lettre: str = field(default="#")


def numero(valeur: float | None) -> str:
    return "" if valeur is None else f"{valeur:g}".replace(".", ",")


def decouper(elements: list, page: int, par_page: int) -> PageListe:
    pages = max(1, (len(elements) + par_page - 1) // par_page)
    page = min(max(1, page), pages)
    debut = (page - 1) * par_page
    return PageListe(elements[debut:debut + par_page], page, pages, len(elements))


_FILTRES = {
    None: "",
    "auteur": "WHERE b.id IN (SELECT book FROM books_authors_link WHERE author = ?)",
    "genre": "WHERE b.id IN (SELECT book FROM books_tags_link WHERE tag = ?)",
    "serie": "WHERE b.id IN (SELECT book FROM books_series_link WHERE series = ?)",
}


def lister(
    conn: sqlite3.Connection,
    page: int,
    par_page: int,
    tri: str = "recent",
    filtre: str | None = None,
    valeur: int | None = None,
    recherche: str = "",
) -> PageListe:
    lignes = conn.execute(
        f"""
        SELECT b.id, b.title, b.sort, b.timestamp, b.last_modified, b.series_index,
               (SELECT s.name FROM series s JOIN books_series_link l ON l.series = s.id
                 WHERE l.book = b.id) AS serie
        FROM books b {_FILTRES[filtre]}
        """,
        () if filtre is None else (valeur,),
    ).fetchall()

    auteurs: dict[int, list[tuple[str, str]]] = {}
    for r in conn.execute(
        """SELECT l.book, a.name, a.sort FROM books_authors_link l
           JOIN authors a ON a.id = l.author ORDER BY l.id"""
    ):
        auteurs.setdefault(r["book"], []).append((r["name"].replace("|", ","), r["sort"]))

    # Chaque mot doit se trouver dans le titre, les auteurs ou la série
    mots = plier(recherche).split()
    if mots:
        def garde(r) -> bool:
            texte = plier(" ".join(
                [r["title"], r["serie"] or ""] + [a[0] for a in auteurs.get(r["id"], [])]
            ))
            return all(m in texte for m in mots)
        lignes = [r for r in lignes if garde(r)]

    lignes.sort(key=lambda r: (cle_tri(r["sort"] or r["title"]), r["id"]))
    if tri == "serie":
        lignes.sort(key=lambda r: r["series_index"] or 0)
    elif tri == "auteur":
        lignes.sort(key=lambda r: min(
            (cle_tri(a[1] or a[0], articles=False) for a in auteurs.get(r["id"], [])), default="~"
        ))
    elif tri == "recent":
        lignes.sort(key=lambda r: r["timestamp"] or "", reverse=True)

    resultat = decouper(lignes, page, par_page)
    ids = [r["id"] for r in resultat.elements]
    formats: dict[int, dict[str, int]] = {}
    for r in conn.execute(
        f"SELECT book, format, uncompressed_size FROM data WHERE book IN ({','.join('?' * len(ids))})",
        ids,
    ):
        formats.setdefault(r["book"], {})[r["format"]] = r["uncompressed_size"]

    livres = []
    for r in resultat.elements:
        dispo = formats.get(r["id"], {})
        choix = next((f for f in PRIORITE if f in dispo), None)
        livres.append(Livre(
            id=r["id"],
            titre=r["title"],
            auteurs=", ".join(a[0] for a in auteurs.get(r["id"], [])),
            serie=f"{r['serie']} {numero(r['series_index'])}".strip() if r["serie"] else "",
            vignette=vignettes.nom(r["id"], r["last_modified"], "s"),
            format=choix,
            taille=dispo.get(choix, 0),
        ))
    resultat.elements = livres
    return resultat


# table, table de liens, colonne de lien, colonne affichée, articles ignorés
_INDEX = {
    "auteur": ("authors", "books_authors_link", "author", "sort", False),
    "genre": ("tags", "books_tags_link", "tag", "name", True),
    "serie": ("series", "books_series_link", "series", "name", True),
}


def index(conn: sqlite3.Connection, sorte: str) -> list[Entree]:
    table, liens, colonne, nom, articles = _INDEX[sorte]
    entrees = []
    for r in conn.execute(
        f"""SELECT t.id, t.name, t.{nom} AS nom, COUNT(l.book) AS nombre
            FROM {table} t JOIN {liens} l ON l.{colonne} = t.id GROUP BY t.id"""
    ):
        affiche = (r["nom"] or r["name"]).replace("|", ",")
        cle = cle_tri(affiche, articles)
        entrees.append(Entree(r["id"], affiche, r["nombre"], cle, initiale(cle)))
    return sorted(entrees, key=lambda e: (e.lettre != "#", e.cle, e.id))


def nom_entree(conn: sqlite3.Connection, sorte: str, id_: int) -> str | None:
    r = conn.execute(f"SELECT name FROM {_INDEX[sorte][0]} WHERE id = ?", (id_,)).fetchone()
    return r["name"].replace("|", ",") if r else None
