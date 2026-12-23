"""Outils de texte : classement, recherche sans accents, noms de fichiers, résumés."""
import re
import unicodedata
from html import escape
from html.parser import HTMLParser
from urllib.parse import quote, urlsplit

_LIGATURES = str.maketrans({
    "œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE", "ß": "ss", "ø": "o", "Ø": "O",
    "ł": "l", "Ł": "L", "’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-",
})

# Sur le texte non désaccentué : « À la recherche » ne doit pas perdre son « À ».
_ARTICLE = re.compile(r"^(?:(?:le|la|les|un|une|des|the|a|an)\s+|l['’]\s*)(?=\S)", re.I)


def sans_accents(texte: str) -> str:
    decompose = unicodedata.normalize("NFKD", texte.translate(_LIGATURES))
    return "".join(c for c in decompose if not unicodedata.combining(c))


def plier(texte: str | None) -> str:
    """Forme de comparaison : minuscules, sans accents, apostrophes unifiées."""
    return " ".join(sans_accents(texte or "").lower().split())


def cle_tri(texte: str, articles: bool = True) -> str:
    """Clé de classement. Ignore l'article initial et la ponctuation de tête."""
    texte = texte.strip()
    if articles:
        texte = _ARTICLE.sub("", texte)
    return re.sub(r"^[^a-z0-9]+", "", plier(texte)) or plier(texte)


def initiale(cle: str) -> str:
    lettre = cle[:1].upper()
    return lettre if "A" <= lettre <= "Z" else "#"


def nom_fichier(titre: str, secours: str) -> tuple[str, str]:
    """Nom sans extension, en (ASCII, Unicode)."""
    unicode_ = "".join(
        c for c in titre.replace("’", "'") if c.isalnum() or c in " -_'"
    )
    unicode_ = " ".join(unicode_.split())[:80].strip() or secours
    ascii_ = sans_accents(unicode_).encode("ascii", "ignore").decode()
    ascii_ = " ".join(ascii_.split())
    if not any(c.isalnum() for c in ascii_):
        ascii_ = secours
    return ascii_, unicode_


def content_disposition(ascii_: str, unicode_: str, extension: str) -> str:
    return (
        f'attachment; filename="{ascii_}.{extension}"; '
        f"filename*=UTF-8''{quote(unicode_ + '.' + extension, safe='')}"
    )


def chemin_interne(cible: str | None) -> str:
    """Ne garde que les chemins de ce site, pour éviter une redirection ouverte."""
    cible = cible or "/"
    if (
        not cible.startswith("/")
        or cible.startswith("//")
        or "\\" in cible
        or any(ord(c) < 33 or ord(c) == 127 for c in cible)
    ):
        return "/"
    parties = urlsplit(cible)
    if parties.scheme or parties.netloc or parties.path in ("/login", "/logout"):
        return "/"
    return cible


class _Resume(HTMLParser):
    """Résumé Calibre réduit à quelques balises sans attribut."""

    GARDE = {"b", "strong", "i", "em"}
    BLOCS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "li", "ul", "ol", "blockquote"}
    IGNORE = {"script", "style"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paragraphes: list[str] = []
        self.courant = ""
        self.ouvertes: list[str] = []
        self.muet = 0

    def _couper(self):
        fin = "".join(f"</{b}>" for b in reversed(self.ouvertes))
        if re.sub(r"<[^>]+>", "", self.courant).strip():
            self.paragraphes.append(self.courant.strip() + fin)
        self.courant = "".join(f"<{b}>" for b in self.ouvertes)

    def handle_starttag(self, tag, attrs):
        if tag in self.IGNORE:
            self.muet += 1
        elif tag in self.BLOCS:
            self._couper()
        elif tag == "br":
            self.courant += "<br>"
        elif tag in self.GARDE:
            self.ouvertes.append(tag)
            self.courant += f"<{tag}>"

    def handle_endtag(self, tag):
        if tag in self.IGNORE:
            self.muet = max(0, self.muet - 1)
        elif tag in self.BLOCS:
            self._couper()
        elif tag in self.GARDE and self.ouvertes and self.ouvertes[-1] == tag:
            self.ouvertes.pop()
            self.courant += f"</{tag}>"

    def handle_data(self, data):
        if not self.muet:
            self.courant += escape(data)


def resume_simple(html: str | None) -> str:
    if not html:
        return ""
    analyseur = _Resume()
    analyseur.feed(html)
    analyseur.close()
    analyseur._couper()
    return "".join(f"<p>{p}</p>" for p in analyseur.paragraphes)
