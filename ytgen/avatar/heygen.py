"""HeyGen avatar videos (API v2 generate + v1 status).

Long scripts are split into scenes at section and sentence boundaries, because HeyGen caps the text
of one scene. Captions are requested so the dead-air and chapter checks can run on real timings.
"""
import re

from .. import http
from .base import AvatarProvider, RenderResult

API = "https://api.heygen.com"
SCENE_CHAR_LIMIT = 4500          # HeyGen allows 5000 per scene; keep a margin
MAX_SCENES = 50


def split_scenes(sections, limit=SCENE_CHAR_LIMIT):
    """sections: list of strings (already stripped of stage notes). Returns scene texts <= limit."""
    scenes = []
    for text in sections:
        text = text.strip()
        if not text:
            continue
        if len(text) <= limit:
            scenes.append(text)
            continue
        cur = ""
        for sentence in re.split(r"(?<=[.!?؟])\s+", text):
            if cur and len(cur) + 1 + len(sentence) > limit:
                scenes.append(cur)
                cur = sentence
            else:
                cur = f"{cur} {sentence}".strip()
        if cur:
            scenes.append(cur)
    if len(scenes) > MAX_SCENES:
        raise ValueError(f"script needs {len(scenes)} scenes; HeyGen allows {MAX_SCENES}")
    return scenes


class HeyGenProvider(AvatarProvider):
    name = "heygen"

    def __init__(self, settings):
        missing = [k for k, v in {"HEYGEN_API_KEY": settings.heygen_api_key,
                                  "HEYGEN_AVATAR_ID": settings.heygen_avatar_id,
                                  "HEYGEN_VOICE_ID": settings.heygen_voice_id}.items() if not v]
        if missing:
            raise ValueError("HeyGen needs " + ", ".join(missing))
        self.s = settings
        self.headers = {"X-Api-Key": settings.heygen_api_key, "accept": "application/json"}

    def payload(self, scenes, title):
        return {
            "title": title[:100],
            "caption": True,
            "dimension": {"width": self.s.heygen_width, "height": self.s.heygen_height},
            "video_inputs": [{
                "character": {"type": "avatar", "avatar_id": self.s.heygen_avatar_id, "avatar_style": "normal"},
                "voice": {"type": "text", "voice_id": self.s.heygen_voice_id, "input_text": text},
                "background": {"type": "color", "value": self.s.heygen_background},
            } for text in scenes],
        }

    def submit(self, sections, title):
        scenes = split_scenes(sections)
        r = http.post_json(f"{API}/v2/video/generate", self.payload(scenes, title), self.headers)
        if r.get("error"):
            return RenderResult(self.name, "", "failed", error=str(r["error"]))
        vid = (r.get("data") or {}).get("video_id", "")
        return RenderResult(self.name, vid, "submitted", extra={"scenes": len(scenes)})

    def status(self, render_id):
        r = http.get_json(f"{API}/v1/video_status.get?video_id={render_id}", self.headers)
        d = r.get("data") or {}
        st = d.get("status", "processing")
        status = {"completed": "completed", "failed": "failed"}.get(st, "processing")
        err = d.get("error")
        return RenderResult(self.name, render_id, status,
                            video_url=d.get("video_url") or "",
                            thumbnail_url=d.get("thumbnail_url") or "",
                            captions_url=d.get("caption_url") or "",
                            duration=float(d.get("duration") or 0),
                            error=(err.get("message") if isinstance(err, dict) else str(err or "")))

    def download(self, url, dest):
        http.download(url, dest)
