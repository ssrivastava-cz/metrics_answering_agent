"""
Application paths and configuration.

Values can be overridden through environment variables (or .env).
Relative paths are resolved against the project root, so the app
behaves the same regardless of the current working directory.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env", override=True)


def _path_setting(env_name: str, default: str) -> Path:
    path = Path(os.getenv(env_name, default))
    return path if path.is_absolute() else BASE_DIR / path


DATA_DIR = _path_setting("DATA_DIR", "data")
DATABASE_PATH = _path_setting("DATABASE_PATH", "database/app.db")

# Any SQLAlchemy URI works here (e.g. postgresql+psycopg://...).
DATABASE_URI = os.getenv("DATABASE_URI", f"sqlite:///{DATABASE_PATH.as_posix()}")

# "replace": reload tables from the CSVs on every start.
# "skip":    load only tables that don't exist yet.
ON_EXISTING_TABLE = os.getenv("ON_EXISTING_TABLE", "replace")

def _scalar_setting(env_name: str):
    """Read an env value, converting numeric strings so "0" stays numeric."""
    raw = os.getenv(env_name)
    if raw is None or raw == "":
        return None
    for cast in (int, float):
        try:
            return cast(raw)
        except ValueError:
            pass
    return raw


# Value used for empty CSV cells. Unset = store NULL (recommended).
CSV_FILL_NA = _scalar_setting("CSV_FILL_NA")

# Store tool outputs (query results) in agent_actions. Off by default:
# results can contain patient-level data. Only the output size is kept.
TRACK_TOOL_OUTPUTS = os.getenv("TRACK_TOOL_OUTPUTS", "false").lower() in {"1", "true", "yes"}

# Origins allowed to call the API from a browser (Vite dev server).
FRONTEND_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS",
        # Vite uses 5173, or 5174 when 5173 is taken.
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174",
    ).split(",")
    if origin.strip()
]

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
MODEL_NAME = os.getenv("MODEL_NAME", "gpt-6-luna")
