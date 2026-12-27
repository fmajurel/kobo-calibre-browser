from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

import vignettes
from config import settings
from database import test_connection
from routes import api, covers, download, kobo
from textes import chemin_interne
from web import page


@asynccontextmanager
async def cycle_de_vie(app: FastAPI):
    arret = vignettes.demarrer()
    yield
    arret.set()


class StatiquesVersionnes(StaticFiles):
    """Cache long pour les fichiers appelés avec ?v=, inchangé pour les autres."""

    async def get_response(self, path, scope):
        reponse = await super().get_response(path, scope)
        if scope.get("query_string", b"").startswith(b"v="):
            reponse.headers["Cache-Control"] = "public, max-age=31536000"
        return reponse


app = FastAPI(
    title="Kobo Calibre Browser",
    description="Interface de navigation Calibre optimisée pour Kobo Clara 2E",
    version="2.0.0",
    docs_url=None,
    redoc_url=None,
    lifespan=cycle_de_vie,
)

# Fichiers statiques
app.mount("/static", StatiquesVersionnes(directory="static"), name="static")


# ── Middleware d'authentification ────────────────────────────────────────────
# Doit être défini AVANT l'ajout de SessionMiddleware ci-dessous
# (SessionMiddleware est ajouté après → devient la couche externe → s'exécute en premier)

# Cloudflare met en cache les URL en .jpg ou .pdf si rien ne l'interdit
SANS_CACHE = {"Cache-Control": "private, no-store"}


@app.middleware("http")
async def require_auth(request: Request, call_next):
    path = request.url.path
    # Chemins publics : login, health, fichiers statiques
    if path == "/login" or path == "/health" or path.startswith("/static/"):
        return await call_next(request)
    # Demandée par les navigateurs à chaque page : réponse vide, sans redirection
    if path == "/favicon.ico":
        return await call_next(request)
    # Vérifier la session
    if not request.session.get("authenticated"):
        # Les appels API reçoivent un 401 JSON (pas une redirection HTML)
        if path.startswith("/api/"):
            return JSONResponse(
                {"detail": "Non authentifié"}, status_code=401, headers=SANS_CACHE
            )
        cible = quote(path, safe="/")
        if request.url.query:
            cible += f"?{request.url.query}"
        return RedirectResponse(
            f"/login?next={quote(cible, safe='')}", status_code=302, headers=SANS_CACHE
        )
    # Prolonge la session de 30 jours à chaque visite : Starlette ne renvoie plus
    # le cookie si la session n'a pas été modifiée
    request.session["authenticated"] = True
    return await call_next(request)


# SessionMiddleware ajouté en dernier → couche externe → s'exécute avant require_auth
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    max_age=30 * 24 * 3600,   # 30 jours
    https_only=True,           # Cookie Secure (HTTPS uniquement)
    same_site="lax",
)

# ── Routers ──────────────────────────────────────────────────────────────────
app.include_router(kobo.router)
app.include_router(covers.router)
app.include_router(download.router, prefix="/download")
app.include_router(api.router)


# ── PWA ───────────────────────────────────────────────────────────────────────

@app.get("/app", response_class=HTMLResponse)
def pwa_shell(request: Request):
    return page(request, "app.html")


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return FileResponse("static/sw.js", media_type="application/javascript")


# ── Routes de login / logout ─────────────────────────────────────────────────

@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request, next: str = "/"):
    cible = chemin_interne(next)
    if request.session.get("authenticated"):
        return RedirectResponse(cible, status_code=302)
    return page(request, "login.html", next=cible, error="")


@app.post("/login", response_class=HTMLResponse)
async def login_submit(
    request: Request,
    password: str = Form(""),
    next: str = Form("/"),
):
    cible = chemin_interne(next)
    if settings.app_password and password == settings.app_password:
        request.session["authenticated"] = True
        return RedirectResponse(cible, status_code=303)
    return page(request, "login.html", 401, next=cible, error="Mot de passe incorrect")


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=302)


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204, headers={"Cache-Control": "public, max-age=2592000"})


# ── Healthcheck ───────────────────────────────────────────────────────────────

@app.get("/health")
def health_check():
    db_ok = test_connection()
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "library_path": str(settings.calibre_library_path),
    }


# ── Gestionnaires d'erreurs ───────────────────────────────────────────────────

@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    detail = getattr(exc, "detail", "")
    message = detail if detail and detail != "Not Found" else "Page introuvable"
    return page(request, "error.html", 404, titre="Erreur", code=404, message=message)


@app.exception_handler(500)
async def server_error_handler(request: Request, exc):
    return page(request, "error.html", 500, titre="Erreur", code=500, message="Erreur du serveur")
