"""Settings, read from environment variables (and an optional .env file in the working folder)."""
import os
import re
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
        value = value.strip(" \t") if value.strip()[:1] in ('"', "'") else re.sub(r"\s+#.*$", "", value).strip()
        os.environ.setdefault(key.strip(), value.strip('"').strip("'"))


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

    # Shorts (Gemini API: voiceover + Omni clips)
    short_provider: str = field(default_factory=lambda: os.environ.get("YTGEN_SHORT_PROVIDER", "mock"))
    gemini_api_key: str = field(default_factory=lambda: os.environ.get("GEMINI_API_KEY", ""))
    gemini_video_model: str = field(default_factory=lambda: os.environ.get("GEMINI_VIDEO_MODEL", "gemini-omni-1.2-flash"))
    gemini_tts_model: str = field(default_factory=lambda: os.environ.get("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts"))
    short_seconds: float = field(default_factory=lambda: _f("YTGEN_SHORT_SECONDS", 27))
    short_resolution: str = field(default_factory=lambda: os.environ.get("YTGEN_SHORT_RESOLUTION", "720p"))
    short_voice: str = field(default_factory=lambda: os.environ.get("YTGEN_SHORT_VOICE", "Kore"))
    short_voice_style: str = field(default_factory=lambda: os.environ.get(
        "YTGEN_SHORT_VOICE_STYLE", "clear, confident and conversational, at a brisk pace"))
    short_caption_font: str = field(default_factory=lambda: os.environ.get("YTGEN_SHORT_CAPTION_FONT", "DejaVu Sans"))
    short_max_cost: float = field(default_factory=lambda: _f("YTGEN_SHORT_MAX_COST", 2.5))

    # Daily run
    daily_upload: str = field(default_factory=lambda: os.environ.get("YTGEN_DAILY_UPLOAD", "private"))
    products_file: Path = field(default_factory=lambda: Path(os.environ.get("YTGEN_PRODUCTS_FILE", "products.json")))
    share_to: str = field(default_factory=lambda: os.environ.get("YTGEN_SHARE_TO", ""))
    meta_page_token: str = field(default_factory=lambda: os.environ.get("META_PAGE_TOKEN", ""))
    facebook_page_id: str = field(default_factory=lambda: os.environ.get("FACEBOOK_PAGE_ID", ""))
    instagram_user_id: str = field(default_factory=lambda: os.environ.get("INSTAGRAM_USER_ID", ""))
    topics_file: Path = field(default_factory=lambda: Path(os.environ.get("YTGEN_TOPICS_FILE", "topics.txt")))
    channel_topic: str = field(default_factory=lambda: os.environ.get(
        "YTGEN_CHANNEL_TOPIC", "practical AI and software development lessons for working developers"))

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
