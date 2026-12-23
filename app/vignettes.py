"""
Vignettes en niveaux de gris, stockées sur le SSD.

Le nom contient l'identifiant du livre et une empreinte de `last_modified`, lu
dans la base : servir une vignette existante ne touche jamais la bibliothèque.
"""
import fcntl
import hashlib
import io
import logging
import os
import re
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from config import settings
from database import get_db

log = logging.getLogger("uvicorn.error")

# À augmenter si le rendu change, pour renouveler noms et caches navigateur
RENDU = "1"
# s = listes, m = fiche. Dimensions exactes du fichier, reprises dans le HTML.
TAILLES = {"s": (80, 114), "m": (300, 428)}
QUALITE = {"s": 70, "m": 72}
_NOM = re.compile(r"^(\d{1,9})-([0-9a-f]{10})-([sm])\.jpg$")


def version(last_modified: str | None) -> str:
    return hashlib.sha1(f"{RENDU}|{last_modified}".encode()).hexdigest()[:10]


def nom(book_id: int, last_modified: str | None, taille: str) -> str:
    return f"{book_id}-{version(last_modified)}-{taille}.jpg"


def analyser(nom_fichier: str) -> tuple[int, str] | None:
    m = _NOM.match(nom_fichier)
    return (int(m.group(1)), m.group(3)) if m else None


def _jpeg(image: Image.Image, taille: str) -> bytes:
    sortie = io.BytesIO()
    image.save(sortie, "JPEG", quality=QUALITE[taille], optimize=True)
    return sortie.getvalue()


@lru_cache
def neutre(taille: str) -> bytes:
    """Image servie quand il n'y a pas de couverture lisible."""
    l, h = TAILLES[taille]
    image = Image.new("L", (l, h), 255)
    trait = max(2, l // 40)
    dessin = ImageDraw.Draw(image)
    dessin.rectangle((0, 0, l - 1, h - 1), outline=0, width=trait)
    for i in range(3):
        y = h * (30 + 12 * i) // 100
        dessin.line((l // 5, y, l * 4 // 5, y), fill=0, width=trait)
    return _jpeg(image, taille)


def _creer(source: Path, cible: Path, taille: str) -> None:
    dimensions = TAILLES[taille]
    with Image.open(source) as image:
        image.draft("L", (dimensions[0] * 2, dimensions[1] * 2))
        gris = image.convert("L")
    gris.thumbnail(dimensions, Image.LANCZOS)
    fond = Image.new("L", dimensions, 255)
    fond.paste(gris, ((dimensions[0] - gris.width) // 2, (dimensions[1] - gris.height) // 2))

    # Écriture atomique : fichier temporaire puis renommage
    fd, temporaire = tempfile.mkstemp(dir=cible.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(_jpeg(fond, taille))
        os.chmod(temporaire, 0o644)
        os.replace(temporaire, cible)
    except BaseException:
        os.unlink(temporaire)
        raise


def generer(book_id: int, chemin_livre: str, last_modified: str | None, taille: str) -> Path | None:
    """Crée la vignette si besoin. None si la couverture est absente ou illisible."""
    cible = settings.thumbs_path / nom(book_id, last_modified, taille)
    if cible.exists():
        return cible
    bibliotheque = settings.calibre_library_path.resolve()
    source = (bibliotheque / chemin_livre / "cover.jpg").resolve()
    if not source.is_relative_to(bibliotheque):
        return None
    try:
        _creer(source, cible, taille)
        return cible
    except Exception as e:  # image abîmée, disque plein, etc. : image neutre
        log.warning("vignette %s impossible : %s", cible.name, type(e).__name__)
        return None


def _passe(echecs: set[str]) -> int:
    with get_db() as conn:
        livres = conn.execute(
            "SELECT id, path, last_modified FROM books WHERE has_cover = 1 ORDER BY timestamp DESC"
        ).fetchall()
    faites = 0
    for livre in livres:
        for taille in TAILLES:
            fichier = nom(livre["id"], livre["last_modified"], taille)
            # Un échec n'est pas retenté, pour ne pas réveiller les disques en boucle
            if fichier in echecs or (settings.thumbs_path / fichier).exists():
                continue
            if generer(livre["id"], livre["path"], livre["last_modified"], taille):
                faites += 1
            else:
                echecs.add(fichier)
    return faites


def _boucle(arret: threading.Event) -> None:
    echecs: set[str] = set()
    verrou = None
    while not arret.is_set():
        try:
            if verrou is None:
                f = open(settings.thumbs_path / ".verrou", "w")
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    verrou = f
                except BlockingIOError:  # l'autre processus uvicorn s'en charge
                    f.close()
            if verrou is not None:
                faites = _passe(echecs)
                if faites:
                    log.info("vignettes : %d créées", faites)
        except Exception as e:
            log.warning("vignettes : passe interrompue (%s)", e)
        arret.wait(settings.thumbs_interval)


def demarrer() -> threading.Event:
    arret = threading.Event()
    threading.Thread(target=_boucle, args=(arret,), daemon=True, name="vignettes").start()
    return arret
