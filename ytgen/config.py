"""Settings, read from environment variables (and an optional .env file in the working folder)."""
import os
from dataclasses import dataclass, field
from pathlib import Path


def load_dotenv(path=".env"):
    """Minimal .env loader: KEY=VALUE lines, # comments. Existing environment variables win."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _f(name, default):
    return float(os.environ.get(name, default))


def _i(name, default):
    return int(os.environ.get(name, default))


@dataclass
class Settings:
    # Where jobs (one folder per video) are kept
    jobs_dir: Path = field(default_factory=lambda: Path(os.environ.get("YTGEN_JOBS_DIR", "jobs")))
    voice_file: Path = field(default_factory=lambda: Path(os.environ.get("YTGEN_VOICE_FILE", "voice.md")))
    language: str = field(default_factory=lambda: os.environ.get("YTGEN_LANGUAGE", "en"))
    words_per_minute: int = field(default_factory=lambda: _i("YTGEN_WORDS_PER_MINUTE", 150))

    # Script writer (Anthropic API)
    anthropic_api_key: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY", ""))
    anthropic_model: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5"))

    # Quality gates
    hook_min: int = field(default_factory=lambda: _i("YTGEN_HOOK_MIN", 55))        # WORKABLE band
    hook_target: int = field(default_factory=lambda: _i("YTGEN_HOOK_TARGET", 72))  # STRONG band
    hook_rewrite_rounds: int = field(default_factory=lambda: _i("YTGEN_HOOK_REWRITE_ROUNDS", 2))
    title_min: int = field(default_factory=lambda: _i("YTGEN_TITLE_MIN", 70))
    max_dead_air: float = field(default_factory=lambda: _f("YTGEN_MAX_DEAD_AIR_SECONDS", 1.5))
    length_tolerance: float = field(default_factory=lambda: _f("YTGEN_LENGTH_TOLERANCE", 0.15))

    # Avatar video
    avatar_provider: str = field(default_factory=lambda: os.environ.get("YTGEN_AVATAR_PROVIDER", "mock"))
    heygen_api_key: str = field(default_factory=lambda: os.environ.get("HEYGEN_API_KEY", ""))
    heygen_avatar_id: str = field(default_factory=lambda: os.environ.get("HEYGEN_AVATAR_ID", ""))
    heygen_voice_id: str = field(default_factory=lambda: os.environ.get("HEYGEN_VOICE_ID", ""))
    heygen_width: int = field(default_factory=lambda: _i("HEYGEN_WIDTH", 1920))
    heygen_height: int = field(default_factory=lambda: _i("HEYGEN_HEIGHT", 1080))
    heygen_background: str = field(default_factory=lambda: os.environ.get("HEYGEN_BACKGROUND_COLOR", "#0b1424"))

    # Publishing
    publisher: str = field(default_factory=lambda: os.environ.get("YTGEN_PUBLISHER", "mock"))
    youtube_client_id: str = field(default_factory=lambda: os.environ.get("YOUTUBE_CLIENT_ID", ""))
    youtube_client_secret: str = field(default_factory=lambda: os.environ.get("YOUTUBE_CLIENT_SECRET", ""))
    youtube_refresh_token: str = field(default_factory=lambda: os.environ.get("YOUTUBE_REFRESH_TOKEN", ""))
    youtube_privacy: str = field(default_factory=lambda: os.environ.get("YOUTUBE_PRIVACY", "private"))
    youtube_category_id: str = field(default_factory=lambda: os.environ.get("YOUTUBE_CATEGORY_ID", "28"))  # Science & Technology

    def voice_profile(self) -> str:
        if self.voice_file.exists():
            return self.voice_file.read_text(encoding="utf-8")
        return ""
