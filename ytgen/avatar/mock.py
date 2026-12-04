"""A stand-in provider for trying the pipeline end to end without spending render credits.

It "renders" instantly: writes captions timed at the configured words per minute (with a short pause
between sections, like a real read) and, when ffmpeg is installed, a silent placeholder MP4 of the
right length. Everything downstream (dead-air, chapters, approval, publish) runs on these files.
"""
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from .base import AvatarProvider, RenderResult

SECTION_PAUSE = 0.6
SENTENCE_PAUSE = 0.25


def srt_time(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def captions_for(sections, wpm):
    cues, t = [], 0.0
    for si, text in enumerate(sections):
        if si:
            t += SECTION_PAUSE
        for sentence in [x for x in re.split(r"(?<=[.!?؟])\s+", text.strip()) if x]:
            n = max(1, len(sentence.split()))
            dur = n / wpm * 60
            cues.append((t, t + dur, sentence))
            t += dur + SENTENCE_PAUSE
    srt = "\n".join(f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{txt}\n" for i, (a, b, txt) in enumerate(cues, 1))
    return srt, (cues[-1][1] if cues else 0.0)


class MockAvatarProvider(AvatarProvider):
    name = "mock"

    def __init__(self, settings):
        self.s = settings
        self.store = Path(settings.jobs_dir) / ".mock-renders"   # survives between CLI runs

    def _get(self, rid):
        f = self.store / f"{rid}.srt"
        if not f.exists():
            return "", 0.0
        srt = f.read_text(encoding="utf-8")
        ends = re.findall(r"--> (\d+):(\d+):(\d+),(\d+)", srt)
        h, m, s, ms = map(int, ends[-1]) if ends else (0, 0, 0, 0)
        return srt, h * 3600 + m * 60 + s + ms / 1000

    def submit(self, sections, title):
        rid = "mock-" + uuid.uuid4().hex[:10]
        srt, _ = captions_for(sections, self.s.words_per_minute)
        self.store.mkdir(parents=True, exist_ok=True)
        (self.store / f"{rid}.srt").write_text(srt, encoding="utf-8")
        return RenderResult(self.name, rid, "submitted", extra={"scenes": len(sections)})

    def status(self, render_id):
        srt, duration = self._get(render_id)
        if not srt:
            return RenderResult(self.name, render_id, "failed", error="unknown mock render")
        return RenderResult(self.name, render_id, "completed", video_url=f"mock://{render_id}.mp4",
                            captions_url=f"mock://{render_id}.srt", duration=round(duration, 2))

    def download(self, url, dest):
        dest = Path(dest)
        rid = url.split("//", 1)[1].rsplit(".", 1)[0]
        srt, duration = self._get(rid)
        if url.endswith(".srt"):
            dest.write_text(srt, encoding="utf-8")
            return
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                            f"color=c=0x0b1424:s=640x360:r=30:d={max(1.0, duration):.2f}",
                            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(dest)], check=True)
        else:
            dest.write_bytes(b"")  # placeholder; nothing will be uploaded from the mock
