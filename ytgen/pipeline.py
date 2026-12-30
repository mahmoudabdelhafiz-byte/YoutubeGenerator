"""The agent loop. `advance()` moves a job forward until it needs a person or is finished.

    new ──write+gates──▶ awaiting_script_approval ──approve──▶ script_approved
        ──render──▶ rendering ──captions checked──▶ awaiting_final_approval ──approve --final──▶
        final_approved ──publish──▶ published

Nothing is rendered (which costs credits) before a person approves the script, and nothing is
published before a person approves the finished video.
"""
import re
import time
from pathlib import Path

from . import gates, shorts, writer
from .avatar import get_provider
from .jobs import FAILED, Job, new_job_id
from .publish import get_publisher


class NotReady(RuntimeError):
    pass


def create(settings, idea, minutes=8.0, audience="", short=False, daily="", product=None):
    if short:
        minutes = round(settings.short_seconds / 60, 2)
    job = Job(id=new_job_id(idea), idea=idea.strip(), minutes=float(minutes), audience=audience.strip(),
              language=settings.language, format="short" if short else "long", daily=daily, product=dict(product or {}))
    job.move("new", "created")
    job.save(settings.jobs_dir)
    return job


def _llm(settings):
    from .llm import AnthropicLLM
    return AnthropicLLM(settings.anthropic_api_key, settings.anthropic_model)


def advance(settings, job, llm=None, avatar=None, publisher=None, wait=True, poll_seconds=20,
            timeout_seconds=3600, media=None):
    root = settings.jobs_dir
    try:
        if job.state == "new":
            llm = llm or _llm(settings)
            job.hooks, job.script_checks, job.packages = [], [], []
            writer.write_hooks(llm, settings, job)
            (shorts if job.format == "short" else writer).write_script(llm, settings, job)
            writer.write_package(llm, settings, job)
            writer.write_seo(llm, settings, job)
            job.move("awaiting_script_approval",
                     f'hook {job.hook["score"]} {job.hook["band"]}, title {job.package["score"]}')
            write_review(settings, job)
            job.save(root)
            return job

        if job.format == "short" and job.state in ("script_approved", "rendering"):
            from .gemini import get_media
            media = media or get_media(settings)
            if job.state == "script_approved":
                job.move("rendering", media.name)
                job.save(root)
            shorts.render(settings, job, media)
            job.move("awaiting_final_approval",
                     f'{job.render["duration"]:.0f}s, about ${job.render["estimated_cost_usd"]:.2f} of clips, checks '
                     + ("ok" if shorts.checks_ok(job) else "need attention"))
            write_review(settings, job)
            job.save(root)
            return job

        if job.state == "script_approved":
            avatar = avatar or get_provider(settings)
            sections = [writer.spoken(s["text"]) for s in job.script["sections"]]
            if job.script.get("cta"):
                sections.append(writer.spoken(job.script["cta"]))
            r = avatar.submit(sections, job.package["title"])
            if r.status == "failed":
                raise RuntimeError(f"render was refused: {r.error}")
            job.render = {"provider": r.provider, "render_id": r.render_id, "submitted": time.time(), **r.extra}
            job.move("rendering", f"{r.provider} {r.render_id}")
            job.save(root)

        if job.state == "rendering":
            avatar = avatar or get_provider(settings)
            started = time.time()
            while True:
                r = avatar.status(job.render["render_id"])
                if r.status == "completed":
                    break
                if r.status == "failed":
                    raise RuntimeError(f"render failed: {r.error}")
                if not wait or time.time() - started > timeout_seconds:
                    job.save(root)
                    return job
                time.sleep(poll_seconds)
            _collect_render(settings, job, avatar, r)
            job.move("awaiting_final_approval", _render_note(job))
            write_review(settings, job)
            job.save(root)
            return job

        if job.state == "final_approved":
            publisher = publisher or get_publisher(settings)
            folder = job.folder(root)
            res = publisher.publish(folder / "video.mp4", job.package["title"], writer.final_description(job),
                                    job.seo.get("tags", []),
                                    thumbnail_path=folder / "thumbnail.jpg", publish_at=job.publish.get("publish_at"))
            job.publish.update({"platform": res.platform, "id": res.id, "url": res.url, "privacy": res.privacy,
                                **res.extra})
            job.move("published", res.url)
            job.save(root)
            return job

        return job
    except (writer.GateFailed, RuntimeError, ValueError) as e:
        job.error = str(e)
        job.move(FAILED, str(e)[:200])
        job.save(root)
        return job


def _collect_render(settings, job, avatar, r):
    folder = job.folder(settings.jobs_dir)
    folder.mkdir(parents=True, exist_ok=True)
    avatar.download(r.video_url, folder / "video.mp4")
    if r.thumbnail_url:
        try:
            avatar.download(r.thumbnail_url, folder / "thumbnail.jpg")
        except Exception:  # a missing thumbnail never blocks the job
            pass
    job.render.update({"video_url": r.video_url, "duration": r.duration, "video": "video.mp4"})

    checks = {}
    if r.captions_url:
        srt = folder / "captions.srt"
        avatar.download(r.captions_url, srt)
        job.render["captions"] = "captions.srt"
        checks["deadair"] = gates.deadair_gate(srt, settings.max_dead_air)
        checks["auto_chapters"] = gates.chapters_from_captions(srt, target=len(job.chapters) or 7)
        job.chapters = retime_chapters(job, srt, r.duration or checks["deadair"].get("duration", 0))
    else:
        checks["deadair"] = {"ok": None, "skipped": "the provider returned no captions"}
        job.chapters = retime_chapters(job, None, r.duration)
    checks["chapters"] = gates.chapters_gate(job.chapters, r.duration or job.seo.get("estimated_seconds", 0))
    job.render_checks = checks


def _words(t):
    return re.sub(r"[^\w\s]", "", t.lower()).split()


def retime_chapters(job, srt_path, duration):
    """Move each estimated chapter to where its section really starts in the rendered captions.
    Falls back to scaling the estimate by the real duration."""
    est = job.seo.get("estimated_seconds") or 0
    scale = (duration / est) if est and duration else 1.0
    cues = []
    if srt_path:
        from .gates import VENDOR  # noqa: F401  (deadair's parser is the single SRT parser)
        cues = gates._load("ytgen_deadair", "yt-edit/deadair.py").load(str(srt_path))
    out, prev = [], 0.0
    titles = {c["title"]: c for c in job.chapters}
    for i, sec in enumerate(job.script["sections"]):
        ch = titles.get(sec["title"].strip())
        if ch is None:          # section was folded into the previous chapter
            continue
        start = ch["start"] * scale
        head = _words(writer.spoken(sec["text"]))[:4]
        if cues and i and head:
            # first cue after the previous chapter that opens with this section's first words
            for a, _, text in cues:
                if a > prev and _words(text)[:4] == head:
                    start = a
                    break
        start = 0 if not out else round(start)
        out.append({"start": start, "title": ch["title"]})
        prev = start
    return gates.merge_short_chapters(out, duration or est)


def _render_note(job):
    d = job.render_checks.get("deadair", {})
    gaps = len(d.get("long_gaps", []))
    return f'{job.render.get("duration", 0):.0f}s, {gaps} long gap(s), chapters ' + \
        ("ok" if job.render_checks.get("chapters", {}).get("ok") else "need attention")


def approve(settings, job, final=False, publish_at=None, by="reviewer"):
    if not final:
        if job.state != "awaiting_script_approval":
            raise NotReady(f"job is {job.state}; script approval happens at awaiting_script_approval")
        job.move("script_approved", f"approved by {by}")
    else:
        if job.state != "awaiting_final_approval":
            raise NotReady(f"job is {job.state}; final approval happens at awaiting_final_approval")
        if publish_at:
            job.publish["publish_at"] = publish_at
        job.move("final_approved", f"approved by {by}" + (f", scheduled {publish_at}" if publish_at else ""))
    job.save(settings.jobs_dir)
    return job


def retry(settings, job):
    """Put a failed job back where it was, keeping everything already written or rendered."""
    if job.state != FAILED:
        raise NotReady(f"job is {job.state}; only a failed job can be retried")
    job.error = ""
    job.move(job.history[-1]["from"], "retry")
    job.save(settings.jobs_dir)
    return job


def reject(settings, job, note):
    """Send a script back for a rewrite with the reviewer's note."""
    if job.state not in ("awaiting_script_approval", "awaiting_final_approval", FAILED):
        raise NotReady(f"job is {job.state}; nothing to reject")
    job.notes.append(note.strip())
    job.error = ""
    job.move("new", "rejected: " + note.strip()[:120])
    job.save(settings.jobs_dir)
    return job


# ------------------------------------------------------------------ what the reviewer reads
def write_review(settings, job):
    L = [f"# {job.package.get('title', job.idea)}", "",
         f"State: **{job.state}**  ·  Job: `{job.id}`", "",
         "## Hook", f"> {job.hook.get('text', '')}", "",
         f"Score **{job.hook.get('score')}** ({job.hook.get('band')}) · formula: {job.hook.get('formula')}",
         "", "| Property | Score |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in job.hook.get("parts", {}).items()]
    L += ["", "Runner-up hooks:"] + [f"- {h['score']} — {h['text']}" for h in job.hooks[1:4]]
    L += ["", "## Promise", job.promise, "", "## Title and thumbnail",
          f"**{job.package.get('title')}**  ·  thumbnail text: **{job.package.get('thumbnail_text')}**  ·  "
          f"score {job.package.get('score')}"]
    for i in job.package.get("issues", []):
        L.append(f"- note: {i['message']}")
    L += ["", "Other options:"] + [f"- {p['score']} {'✓' if p['ok'] else '✗'} {p['title']} / {p['thumbnail_text']}"
                                   for p in job.packages[1:6]]
    last = job.script_checks[-1] if job.script_checks else {}
    L += ["", "## Script",
          f"{last.get('words')} words ≈ {last.get('estimated_seconds', 0) // 60} min "
          f"{last.get('estimated_seconds', 0) % 60} s (target {last.get('target_words')} words) · "
          f"{len(job.script_checks)} draft(s)", ""]
    for s in job.script.get("sections", []):
        L += [f"### {s['title']}", s["text"], ""]
        if s.get("visual"):
            L += [f"*Shot:* {s['visual']}", ""]
    if job.script.get("claims"):
        L += ["### Check these facts before publishing"] + [f"- [ ] {c}" for c in job.script["claims"]] + [""]
    if job.script.get("cta"):
        L += ["### Call to action", job.script["cta"], ""]
    L += ["## Description", job.seo.get("description", ""), "", "Tags: " + ", ".join(job.seo.get("tags", [])),
          "", "Target queries: " + "; ".join(job.seo.get("queries", []))]
    if job.chapters:
        L += ["", "## Chapters", "```", gates.chapters_block(job.chapters), "```"]
    if job.render_checks:
        d = job.render_checks.get("deadair", {})
        L += ["", "## Rendered video checks",
              f"Duration: {job.render.get('duration', 0):.0f} s · file: `{job.render.get('video', '')}`"]
        if d.get("skipped"):
            L.append(f"- Dead air: skipped ({d['skipped']})")
        else:
            L.append(f"- Dead air: {'ok' if d.get('ok') else 'gaps over %.1fs found' % settings.max_dead_air}"
                     f" · {len(d.get('fillers', []))} filler · {len(d.get('repeats', []))} restart(s)")
            for g in d.get("long_gaps", [])[:10]:
                L.append(f"  - {g['start']:.1f}s → {g['end']:.1f}s ({g['why']})")
        n = job.render_checks.get("length")
        if n:
            L.append(f"- Length: {'ok' if n['ok'] else 'outside the target'} ({n['seconds']} s)")
        c = job.render_checks.get("chapters")
        if c:
            L.append(f"- Chapters: {'ok' if c.get('ok') else '; '.join(c.get('problems', []))}")
    if job.state == "awaiting_script_approval":
        L += ["", "---", f"Approve: `python -m ytgen approve {job.id}`  ·  "
                         f"Rewrite: `python -m ytgen reject {job.id} \"what to change\"`"]
    elif job.state == "awaiting_final_approval":
        L += ["", "---", f"Publish: `python -m ytgen approve {job.id} --final`  ·  "
                         f"Rewrite: `python -m ytgen reject {job.id} \"what to change\"`"]
    path = Path(job.folder(settings.jobs_dir)) / "review.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return path
