"""Central configuration for MedMatch.

Everything the app needs to know that lives outside the code — database URL,
which LLM endpoint to hit, which model each task uses — is read from the
`.env` file at the repo root (real environment variables win over the file).

Why pydantic-settings instead of os.getenv everywhere:
  - one typed object, validated once at startup (a missing/!misspelled var
    fails loudly here instead of as a None deep inside a request),
  - a single place to see every knob the app has,
  - per-task model overrides without scattering getenv calls.

The LLM provider is swappable: point LLM_BASE_URL / LLM_MODEL / LLM_API_KEY at
any OpenAI-compatible endpoint (we use Google's free Gemini one by default).
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# src/medmatch/config.py -> parents[2] is the repo root. We resolve paths
# against the repo root (not the current working directory) so the app and the
# tests find the same .env and the same cache file no matter where they're run.
REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",  # ignore unrelated vars already in .env
    )

    # --- database (your existing Neon cloud Postgres) ---
    database_url: str

    # --- LLM provider (OpenAI-compatible; default = free Gemini endpoint) ---
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_api_key: str
    llm_model: str = "gemini-flash-lite-latest"

    # Per-task model overrides. Leave unset to use llm_model. This lets you,
    # say, run cheap/fast criteria parsing on one model and careful eligibility
    # matching on another, all from .env (LLM_MODEL_MATCHING=..., etc.).
    llm_model_criteria: str | None = None   # splitting eligibility text into criteria
    llm_model_profile: str | None = None    # extracting free-text facts into the profile
    llm_model_matching: str | None = None    # judging a trial's criteria vs the profile
    llm_model_question: str | None = None    # phrasing a follow-up question

    # --- LLM behaviour ---
    llm_temperature: float = 0.0            # deterministic: same input -> same output
    llm_max_retries: int = 1                # one retry on invalid JSON, with the error
    llm_timeout: float = 60.0               # per-request timeout (seconds)
    llm_json_mode: bool = True              # ask the endpoint for a JSON object

    # On-disk cache for LLM calls (local SQLite, NOT the shared cloud DB).
    llm_cache_path: str = str(REPO_ROOT / "llm_cache.sqlite")

    def model_for_task(self, task: str) -> str:
        """Return the model configured for `task`, falling back to llm_model.

        e.g. task="matching" -> self.llm_model_matching or self.llm_model.
        An unknown task name simply uses the default model.
        """
        override = getattr(self, f"llm_model_{task}", None)
        return override or self.llm_model


# A single shared instance, imported everywhere as `from .config import settings`.
settings = Settings()  # type: ignore[call-arg]
