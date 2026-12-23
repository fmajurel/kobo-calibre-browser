from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Chemin vers la bibliothèque Calibre (monté en volume Docker)
    calibre_library_path: Path = Path("/calibre-library")

    # Écrans de la liseuse : nombre de lignes par page, sans défilement.
    # 6 tient à coup sûr sur une Clara 2E ; essayer 7 ou 8 si /diag montre de la place.
    books_per_page: int = 6
    # Auteurs, genres et séries par page (sous la grille des lettres)
    index_per_page: int = 6

    # Vignettes en niveaux de gris (volume sur le SSD)
    thumbs_path: Path = Path("/vignettes")
    # Intervalle entre deux recherches de vignettes manquantes, en secondes
    thumbs_interval: int = 600

    # Niveau de log
    log_level: str = "info"

    # Authentification in-app
    app_password: str = ""          # Obligatoire — APP_PASSWORD dans .env
    session_secret: str = "change-me-in-production"  # SESSION_SECRET dans .env

    @property
    def calibre_db_path(self) -> Path:
        return self.calibre_library_path / "metadata.db"


settings = Settings()
