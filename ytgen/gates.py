"""The quality gates. Each one wraps a tool from youtube-agent-skill (vendored, unchanged) and returns
a plain dict with `ok` plus what failed, so the pipeline can rewrite and try again.

  hook_gate      yt-script/hookscore.py   five-property hook score, 0-100
  title_gate     yt-package/title.py      title + thumbnail lint
  chapters_gate  YouTube's chapter rules  (>= 3, starts at 0:00, each >= 10s)
  deadair_gate   yt-edit/deadair.py       gaps, filler and restarts in the rendered captions
  chapters_from_captions  yt-chapters/chapters.py  boundaries from the real pauses
"""
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

VENDOR = Path(__file__).parent / "vendor" / "youtube_agent_skill"


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, VENDOR / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


hookscore = _load("ytgen_hookscore", "yt-script/hookscore.py")
titlelint = _load("ytgen_titlelint", "yt-package/title.py")
HOOK_FORMULAS = json.loads((VENDOR / "yt-script" / "hooks.json").read_text(encoding="utf-8"))["hooks"]

# Title issues that stop a package outright. The rest (no-number, mobile, vague, front-load) lower
# the score, and the score has its own floor.
BLOCKING_TITLE_ISSUES = {"length", "duplicate", "thumb-length", "shouting"}
CHAPTER_MIN_SECONDS = 10.0


# ---------------------------------------------------------------- hooks
def hook_gate(text, minimum):
    parts, verdict, formula, hits = hookscore.score(text)
    weakest = min(parts, key=parts.get)
    return {
        "ok": verdict >= minimum,
        "text": text,
        "score": verdict,
        "band": hookscore.band(verdict),
        "parts": parts,
        "formula": formula,
        "weakest": weakest,
        "fix": hookscore.FIX[weakest],
    }


# ---------------------------------------------------------------- title + thumbnail
def title_gate(title, thumb, minimum):
    r = titlelint.check(title, thumb)
    blocking = [code for code, _ in r["issues"] if code in BLOCKING_TITLE_ISSUES]
    return {
        "ok": not blocking and r["score"] >= minimum,
        "title": r["title"],
        "thumbnail_text": thumb,
        "score": r["score"],
        "chars": r["chars"],
        "issues": [{"code": c, "message": m} for c, m in r["issues"]],
        "blocking": blocking,
        "good": r["good"],
    }


# ---------------------------------------------------------------- chapters
def mmss(t):
    t = int(round(t))
    h, m, s = t // 3600, (t % 3600) // 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def chapters_gate(chapters, duration):
    """chapters: [{"start": seconds, "title": str}], sorted. YouTube ignores the whole block if any rule breaks."""
    problems = []
    if len(chapters) < 3:
        problems.append(f"{len(chapters)} chapters - YouTube needs at least 3")
    if chapters and chapters[0]["start"] != 0:
        problems.append("the first chapter must start at 0:00")
    for i, c in enumerate(chapters):
        end = chapters[i + 1]["start"] if i + 1 < len(chapters) else duration
        if end - c["start"] < CHAPTER_MIN_SECONDS:
            problems.append(f'"{c["title"]}" is {end - c["start"]:.0f}s - each chapter needs at least 10s')
    return {"ok": not problems, "problems": problems}


def chapters_block(chapters):
    return "\n".join(f'{mmss(c["start"])} {c["title"]}' for c in chapters)


def merge_short_chapters(chapters, duration):
    """Fold any chapter under 10s into the one before it, so the block is never silently dropped."""
    out = []
    for i, c in enumerate(chapters):
        end = chapters[i + 1]["start"] if i + 1 < len(chapters) else duration
        if out and end - c["start"] < CHAPTER_MIN_SECONDS:
            continue
        out.append(dict(c))
    if out:
        out[0]["start"] = 0
    # the last one may still be short: fold it backwards
    while len(out) > 1 and duration - out[-1]["start"] < CHAPTER_MIN_SECONDS:
        out.pop()
    return out


# ---------------------------------------------------------------- transcript tools (CLI, run as-is)
def _run_tool(rel, srt_path, *args):
    cmd = [sys.executable, "-I", str(VENDOR / rel), str(srt_path), *args, "--json"]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        return None, (p.stdout + p.stderr).strip()[:300]
    try:
        return json.loads(p.stdout), ""
    except json.JSONDecodeError:
        return None, p.stdout.strip()[:300]


def deadair_gate(srt_path, max_gap):
    data, err = _run_tool("yt-edit/deadair.py", srt_path)
    if data is None:
        return {"ok": False, "error": err or "deadair.py failed", "cuts": []}
    long_gaps = [c for c in data["cuts"] if c["kind"] == "DEAD" and _gap_seconds(c) > max_gap]
    return {
        "ok": not long_gaps,
        "duration": data["duration"],
        "cuts": data["cuts"],
        "long_gaps": long_gaps,
        "fillers": [c for c in data["cuts"] if c["kind"] == "FILLER"],
        "repeats": [c for c in data["cuts"] if c["kind"] == "REPEAT"],
        "would_remove": data["removed"],
    }


def _gap_seconds(cut):
    m = re.match(r"([\d.]+)s gap", cut.get("why", ""))
    return float(m.group(1)) if m else cut["end"] - cut["start"]


def chapters_from_captions(srt_path, target=7):
    data, err = _run_tool("yt-chapters/chapters.py", srt_path, "--target", str(target))
    if data is None:
        return {"valid": False, "chapters": [], "error": err}
    return data


def write_temp_srt(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".srt", delete=False, encoding="utf-8")
    f.write(text)
    f.close()
    return Path(f.name)
