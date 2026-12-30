"""Shorts: a ~27 second vertical video made of three scenes.

One narrator reads all scenes (TTS), so the voice never changes between clips. The voice is made first
because it is cheap and sets each clip's exact length; clips are bought only once the total fits the
time and cost limits. Finished pieces are cached in the job folder, so a retry pays only for what is missing.
"""
import hashlib
import math
import os
import re
import subprocess

from . import gates, products, writer
from .avatar.mock import srt_time
from .gemini import run_ffmpeg

SCENES = 3
MIN_SCENE_WORDS = 10
SCENE_PAUSE = 0.25
CLIP_MIN, CLIP_MAX = 3, 15               # what one Omni request accepts, in seconds
MAX_SPEEDUP = 1.2                        # beyond this the narrator sounds rushed
PRICE = {"360p": 0.0232, "720p": 0.0695, "1080p": 0.1043, "4k": 0.2085}   # USD per second, Dec 2026
CLIP_RULES = ("Vertical 9:16 shot. No on-screen text, captions, letters, logos or brand names. "
              "No real or recognisable people. Nobody speaks to camera.")


# ------------------------------------------------------------------ script
def check_script(script, hook_text, settings, product=None):
    problems = []
    scenes = script.get("sections") or []
    if len(scenes) != SCENES:
        problems.append(f"{len(scenes)} scenes - write exactly {SCENES}")
    for i, s in enumerate(scenes, 1):
        if not s.get("title") or not s.get("text") or not s.get("visual"):
            problems.append(f"scene {i} needs a title, text and visual")
        elif writer.word_count(s["text"]) < MIN_SCENE_WORDS:
            problems.append(f"scene {i} has {writer.word_count(s['text'])} words - at least {MIN_SCENE_WORDS}")
    words = sum(writer.word_count(s.get("text") or "") for s in scenes)
    target = round(settings.short_seconds * settings.words_per_minute / 60)
    lo, hi = round(target * (1 - settings.length_tolerance)), round(target * (1 + settings.length_tolerance))
    if not lo <= words <= hi:
        problems.append(f"{words} spoken words - write {lo}-{hi} (aim for {target})")
    first = writer.spoken(scenes[0].get("text") or "") if scenes else ""
    if not writer._norm(first).startswith(writer._norm(hook_text)):
        problems.append("scene 1 must open with the approved hook, word for word")
    if any(writer.SUBSCRIBE.search(s.get("text") or "") for s in scenes):
        problems.append("no subscribe or like ask in a Short this length")
    if product and scenes and product["name"].lower() not in (scenes[-1].get("text") or "").lower():
        problems.append(f"the last scene must name {product['name']}")
    return {"ok": not problems, "problems": problems, "words": words, "target_words": target,
            "estimated_seconds": round(words / settings.words_per_minute * 60)}


def write_script(llm, settings, job, max_attempts=3):
    target, feedback, check = round(settings.short_seconds * settings.words_per_minute / 60), "", {}
    promote = ""
    if job.product:
        promote = (f"\n- Scenes 1 and 2 are useful even to someone who never buys: show the problem and why it happens. "
                   f"Scene 3 says how {job.product['name']} deals with it, using its exact name once, and ends by "
                   "inviting the viewer to look it up. Do not read out a web address; it is shown on screen.")
    for attempt in range(1, max_attempts + 1):
        script = llm.json(writer._system(settings, "the script writer"), f"""Write a {settings.short_seconds:.0f}-second vertical Short.
Idea: {job.idea}
Promise (deliver it fully inside this video): {job.promise}
Approved hook (the first words, verbatim): {job.hook["text"]}
Length: about {target} spoken words in total. A narrator reads it over generated footage.

Rules:
- Exactly {SCENES} scenes: hook, the insight, the thing to do or remember. Roughly equal length.
- Teach one specific, useful thing. Give a reason or an example, not a generic tip.
- Never invent statistics, studies, quotes or product claims. If a figure is illustrative, say so aloud.
- "visual" is in English: one continuous shot for a video model - subject, action, setting, camera
  move, light. Show objects, places or metaphors. No screens with readable text, no real people.
- Keep the same visual style across the scenes.{promote}
- "claims": every factual statement a person should verify before publishing.
{writer._notes(job)}{feedback}
JSON: {{"sections": [{{"title": "...", "text": "...", "visual": "..."}}], "claims": ["..."]}}""",
                          step=f"short-script-{attempt}")
        check = check_script(script, job.hook["text"], settings, job.product)
        job.script_checks.append({"attempt": attempt, **check})
        if check["ok"]:
            script["cta"] = ""
            job.script = script
            return script
        feedback = "\nYour previous draft failed these checks - fix every one:\n- " + "\n- ".join(check["problems"])
    raise writer.GateFailed(f"script failed its checks after {max_attempts} attempts: " + "; ".join(check["problems"]))


# ------------------------------------------------------------------ render
def _cached(path, make):
    """Make a file once. It is written under a temporary name first, so a partial file is never reused."""
    if not path.exists():
        tmp = path.with_name("part-" + path.name)
        make(tmp)
        os.replace(tmp, path)
    return path


def _key(*parts):
    return hashlib.sha1("|".join(map(str, parts)).encode("utf-8")).hexdigest()[:10]


def media_seconds(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(p.stdout.strip())
    except ValueError:
        raise RuntimeError(f"unreadable media file {path.name}: {p.stderr.strip()[:200]}") from None


def caption_cues(scenes, size=4):
    """scenes: [(start, spoken seconds, text)] -> short cues timed by their share of the characters."""
    cues = []
    for start, seconds, text in scenes:
        words = text.split()
        groups = [" ".join(words[i:i + size]) for i in range(0, len(words), size)]
        total, t = sum(map(len, groups)) or 1, start
        for g in groups:
            end = t + seconds * len(g) / total
            cues.append((t, end, g))
            t = end
    return cues


def _ass_time(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def write_captions(folder, cues, font, card=None):
    (folder / "captions.srt").write_text("\n".join(
        f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{t}\n" for i, (a, b, t) in enumerate(cues, 1)), encoding="utf-8")
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, "
            "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Cap,{font},76,&H00FFFFFF,&H00000000,&H64000000,-1,1,6,2,2,110,110,560,-1\n"
            f"Style: Card,{font},64,&H00FFFFFF,&H00000000,&H64000000,-1,1,6,2,8,90,90,300,-1\n\n[Events]\n"
            "Format: Layer, Start, End, Style, Text\n")
    clean = lambda t: re.sub(r"[{}\\]", "", t)  # noqa: E731  (these are control characters in ASS)
    (folder / "captions.ass").write_text(head + "\n".join(
        f"Dialogue: 0,{_ass_time(a)},{_ass_time(b)},Cap,{clean(t)}" for a, b, t in cues) + "\n"
        + (f"Dialogue: 1,{_ass_time(card[0])},{_ass_time(card[1])},Card,{clean(card[2])}\\N{clean(card[3])}\n"
           if card else ""), encoding="utf-8")


def render(settings, job, media):
    folder = job.folder(settings.jobs_dir)
    parts = folder / "parts"
    parts.mkdir(parents=True, exist_ok=True)
    scenes = job.script["sections"]
    texts = [writer.spoken(s["text"]) for s in scenes]

    voices = [_cached(parts / f"voice-{_key(media.name, settings.short_voice, settings.short_voice_style, t)}.wav",
                      lambda p, t=t: media.speak(t, p))
              for t in (products.spoken_name(job.product, x) for x in texts)]
    spoken = [media_seconds(v) for v in voices]
    limit = settings.short_seconds + 1
    total = sum(spoken) + SCENE_PAUSE * len(spoken)
    speed = max(1.0, total / limit)
    if speed > MAX_SPEEDUP:
        raise RuntimeError(f"the narration runs {total:.0f}s and the limit is {limit:.0f}s; no video was bought. "
                           "Lower YTGEN_WORDS_PER_MINUTE or ask for a shorter script")
    spoken = [s / speed for s in spoken]
    lengths = [s + SCENE_PAUSE for s in spoken]
    buy = [max(CLIP_MIN, math.ceil(x)) for x in lengths]
    if max(buy) > CLIP_MAX:
        raise RuntimeError(f"a scene needs {max(buy)}s and one clip can be {CLIP_MAX}s; no video was bought")
    if settings.short_resolution not in PRICE:
        raise ValueError(f"YTGEN_SHORT_RESOLUTION must be one of {', '.join(PRICE)}")
    cost = sum(buy) * PRICE[settings.short_resolution]
    if cost > settings.short_max_cost:
        raise RuntimeError(f"clips would cost about ${cost:.2f}, over YTGEN_SHORT_MAX_COST "
                           f"(${settings.short_max_cost:.2f}); no video was bought")

    clips = []
    for scene, seconds in zip(scenes, buy):
        prompt = f"{scene['visual'].strip()}\n{CLIP_RULES}"
        key = _key(media.name, settings.gemini_video_model, settings.short_resolution, seconds, prompt)
        clips.append(_cached(parts / f"clip-{key}.mp4", lambda p, a=prompt, n=seconds: media.clip(a, n, p)))

    starts = [sum(lengths[:i]) for i in range(len(lengths))]
    end = sum(lengths)
    # web addresses in Shorts and Reels text cannot be tapped, so the address is shown in the video
    card = (max(starts[-1], end - 5), end, job.product["name"], job.product["url"]) if job.product else None
    write_captions(folder, caption_cues(list(zip(starts, spoken, texts))), settings.short_caption_font, card)

    args, graph, pads = [], [], ""
    for i, (clip, voice, length) in enumerate(zip(clips, voices, lengths)):
        args += ["-i", clip.relative_to(folder), "-i", voice.relative_to(folder)]
        # the clip's own sound is dropped: the model may add speech or music of its own
        graph.append(f"[{2 * i}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,"
                     f"tpad=stop_mode=clone:stop_duration=2,trim=duration={length:.3f},setpts=PTS-STARTPTS[v{i}]")
        graph.append(f"[{2 * i + 1}:a]atempo={speed:.4f},aresample=48000,aformat=channel_layouts=stereo,apad,"
                     f"atrim=duration={length:.3f},asetpts=PTS-STARTPTS[a{i}]")
        pads += f"[v{i}][a{i}]"
    graph.append(f"{pads}concat=n={len(clips)}:v=1:a=1[v][a]")
    graph.append("[v]ass=captions.ass[vout];[a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
    run_ffmpeg([*args, "-filter_complex", ";".join(graph), "-map", "[vout]", "-map", "[aout]",
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "part-video.mp4"], cwd=folder)
    os.replace(folder / "part-video.mp4", folder / "video.mp4")

    duration = media_seconds(folder / "video.mp4")
    job.render = {"provider": media.name, "duration": round(duration, 2), "video": "video.mp4",
                  "captions": "captions.srt", "clip_seconds": buy,
                  "estimated_cost_usd": round(cost, 2) if media.name != "mock" else 0.0}
    long_enough = settings.short_seconds * 0.7 <= duration <= limit + 0.5
    job.render_checks = {"deadair": gates.deadair_gate(folder / "captions.srt", settings.max_dead_air),
                         "length": {"ok": long_enough, "seconds": round(duration, 1)}}


def checks_ok(job):
    return all(c.get("ok") for c in job.render_checks.values()) and bool(job.render_checks)
