"""Google Gemini API for Shorts: voiceover (TTS) and video clips (Omni), over plain HTTPS.

This is the paid developer API, billed to a Google Cloud project. Google Flow has no API, and Flow /
Google AI Pro credits cannot be spent here.

A clip request costs money as soon as Google accepts it, so nothing in this file retries one.
"""
import base64
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import http

API = "https://generativelanguage.googleapis.com/v1beta"


def run_ffmpeg(args, cwd=None):
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is not installed; Shorts need it to assemble the video")
    p = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], cwd=cwd,
                       capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError("ffmpeg failed: " + p.stderr.strip()[-400:])


def find_output(reply, kind):
    """The audio/video item of an Interactions API reply."""
    for step in reply.get("steps") or []:
        if step.get("type") == "model_output":
            for item in step.get("content") or []:
                if item.get("type") == kind and (item.get("data") or item.get("uri")):
                    return item
    said = " ".join(i.get("text", "") for s in reply.get("steps") or [] for i in s.get("content") or []
                    if i.get("type") == "text").strip()
    detail = said or reply.get("error") or "no reason given (often the safety filter)"
    raise RuntimeError(f"Gemini returned no {kind} (status {reply.get('status')}): {str(detail)[:300]}")


class GeminiMedia:
    name = "gemini"

    def __init__(self, settings):
        if not settings.gemini_api_key:
            raise ValueError("Shorts need GEMINI_API_KEY (from Google AI Studio, on a project with billing on)")
        self.s = settings
        self.headers = {"x-goog-api-key": settings.gemini_api_key}

    def _create(self, body, timeout):
        try:
            return http.post_json(f"{API}/interactions", body, self.headers, timeout=timeout)
        except OSError as e:
            raise RuntimeError(f"no answer from the Gemini API: {e}") from e

    def speak(self, text, dest):
        reply = self._create({
            "model": self.s.gemini_tts_model,
            "input": [{"type": "user_input", "content": [{
                "type": "text", "text": text,
                "annotations": [{"type": "speech_metadata", "style": self.s.short_voice_style}]}]}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": self.s.short_voice}]},
        }, timeout=180)
        Path(dest).write_bytes(base64.b64decode(find_output(reply, "audio")["data"]))

    def clip(self, prompt, seconds, dest):
        """Generate one clip. The hosted address is kept beside it until the download succeeds, so a
        failed download is picked up again without paying for a second generation."""
        dest = Path(dest)
        pending = dest.with_suffix(".uri")
        if not pending.exists():
            reply = self._create({
                "model": self.s.gemini_video_model,
                "input": prompt,
                "response_format": {"type": "video", "aspect_ratio": "9:16", "duration": f"{seconds}s",
                                    "resolution": self.s.short_resolution, "delivery": "uri"},
            }, timeout=900)
            item = find_output(reply, "video")
            if item.get("data"):
                dest.write_bytes(base64.b64decode(item["data"]))
                return
            pending.write_text(item["uri"], encoding="utf-8")
        self._fetch(pending.read_text(encoding="utf-8"), dest)
        pending.unlink()

    def _fetch(self, uri, dest, timeout=600):
        m = re.search(r"files/([\w-]+)", uri)
        if not m:
            raise RuntimeError(f"unexpected file address from Gemini: {uri[:120]}")
        url, deadline = f"{API}/files/{m.group(1)}", time.time() + timeout
        try:
            while True:
                state = http.get_json(url, self.headers).get("state")
                if state == "ACTIVE":
                    break
                if state == "FAILED" or time.time() > deadline:
                    raise RuntimeError(f"the generated clip did not become available (state {state})")
                time.sleep(5)
            _, _, raw = http.request("GET", url + ":download?alt=media", self.headers, timeout=600)
        except OSError as e:
            raise RuntimeError(f"could not download the clip: {e}") from e
        dest.write_bytes(raw)


class MockMedia:
    """Free stand-in: a quiet tone as long as the narration would be, and plain coloured clips."""
    name = "mock"
    COLOURS = ["0x14324a", "0x2d5a4a", "0x5a3d2d", "0x3d2d5a"]

    def __init__(self, settings):
        self.s, self.calls = settings, []

    def speak(self, text, dest):
        self.calls.append(("speak", text))
        seconds = max(1, len(text.split())) / self.s.words_per_minute * 60
        run_ffmpeg(["-f", "lavfi", "-i", f"sine=frequency=220:sample_rate=24000:duration={seconds:.3f}",
                    "-af", "volume=0.2", dest])

    def clip(self, prompt, seconds, dest):
        self.calls.append(("clip", seconds))
        colour = self.COLOURS[len(self.calls) % len(self.COLOURS)]
        run_ffmpeg(["-f", "lavfi", "-i", f"color=c={colour}:s=720x1280:r=24:d={seconds}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", dest])


def get_media(settings):
    name = settings.short_provider.lower()
    if name == "gemini":
        return GeminiMedia(settings)
    if name == "mock":
        return MockMedia(settings)
    raise ValueError(f"unknown Shorts provider: {settings.short_provider} (use gemini or mock)")
