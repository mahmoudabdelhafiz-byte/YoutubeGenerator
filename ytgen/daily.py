"""One Short a day, unattended. Meant for cron: running it again on the same day continues that day's
job instead of starting (and paying for) another.

YTGEN_DAILY_UPLOAD decides how far it goes:
  review   stop with the finished video on disk; you run `approve <id> --final --run`
  private  upload it as private; you watch it in YouTube Studio and make it public there (default)
  public   publish with no human check
"""
import contextlib
import dataclasses
import os
import time

from . import pipeline, products, share, shorts, writer
from .jobs import FAILED, list_jobs

MODES = ("review", "private", "public")
WRITE_ATTEMPTS = 3
MAX_WAITING = 3             # stop buying videos when this many are still unreviewed on disk
STALE_LOCK_SECONDS = 3 * 3600


class Busy(RuntimeError):
    pass


def pick_angle(settings, jobs, llm, product):
    """A new idea for a product's turn, different from every earlier video about it."""
    past = [j.idea for j in jobs if j.product.get("name") == product["name"]]
    for _ in range(3):
        topic = (llm.json(writer._system(settings, "the channel editor"), f"""Pick the idea for today's Short.
Audience: {product["audience"]}
{products.brief(product)}
Earlier videos about it (choose a clearly different problem and format):
{chr(10).join("- " + x for x in past[-40:]) or "- none yet"}

Start from one real, everyday problem this audience has that one of the facts addresses. Phrase it as the
viewer's problem, not as an advert. Vary the format: mistake, story, how it works, myth, checklist.
JSON: {{"topic": "..."}}""", step="topic").get("topic") or "").strip()
        if topic and writer._norm(topic) not in {writer._norm(x) for x in past}:
            return topic
    raise RuntimeError(f"no new idea found for {product['name']}; pass one with --topic")


def pick_topic(settings, jobs, llm):
    """First unused line of the topics file; when it runs out, ask the model for a new angle."""
    used = {writer._norm(j.idea) for j in jobs}
    if settings.topics_file.exists():
        for line in settings.topics_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and writer._norm(line) not in used:
                return line
    recent = "\n".join(f"- {j.idea}" for j in jobs[-60:]) or "- none yet"
    for _ in range(3):
        topic = (llm.json(writer._system(settings, "the channel editor"), f"""Pick tomorrow's Short.
Channel: {settings.channel_topic}
Already covered (do not repeat or rephrase any of these):
{recent}

One narrow, practical idea a viewer can use today. It must stay true for a year: no news, prices, version
numbers or product rankings. Vary the format from the recent ones (mistake, comparison, how it works, myth).
JSON: {{"topic": "..."}}""", step="topic").get("topic") or "").strip()
        if topic and writer._norm(topic) not in used:
            return topic
    raise RuntimeError("no new topic found; add lines to " + str(settings.topics_file))


@contextlib.contextmanager
def locked(settings):
    """Daily and share runs never overlap, so nothing is bought or posted twice."""
    settings.jobs_dir.mkdir(parents=True, exist_ok=True)
    lock = settings.jobs_dir / ".daily.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime > STALE_LOCK_SECONDS:
        lock.unlink()
    try:
        os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
    except FileExistsError:
        raise Busy(f"another run is in progress ({lock})") from None
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def run(settings, topic=None, llm=None, media=None, publisher=None, today=None, product=None, sharers=None):
    mode = settings.daily_upload.lower()
    if mode not in MODES:
        raise ValueError(f"YTGEN_DAILY_UPLOAD must be one of {', '.join(MODES)}")
    if mode != "review":
        settings = dataclasses.replace(settings, youtube_privacy=mode)
    with locked(settings):
        sharers = share.get_sharers(settings) if sharers is None else sharers    # bad settings stop it before spending
        job = _run(settings, mode, topic, llm, media, publisher, today or time.strftime("%Y-%m-%d"), product)
        if mode == "public" and job.state == "published":
            share.share_job(settings, job, sharers)
        return job


def _run(settings, mode, topic, llm, media, publisher, today, product):
    jobs = list_jobs(settings.jobs_dir)
    job = next((j for j in jobs if j.daily == today), None)
    if job is None:
        waiting = [j.id for j in jobs if j.daily and j.state == "awaiting_final_approval"]
        if len(waiting) >= MAX_WAITING:
            raise RuntimeError(f"{len(waiting)} daily videos are waiting for your review; nothing new was made: "
                               + ", ".join(waiting))
        llm = llm or pipeline._llm(settings)
        items = products.load(settings.products_file)
        item = products.pick(items, jobs, product) if items or product else None
        idea = topic or (pick_angle(settings, jobs, llm, item) if item else pick_topic(settings, jobs, llm))
        job = pipeline.create(settings, idea, audience=item["audience"] if item else "", short=True, daily=today,
                              product=item)
    elif job.state == FAILED:
        pipeline.retry(settings, job)

    for attempt in range(1, WRITE_ATTEMPTS + 1):   # rewriting is cheap; a failed render or upload is not repeated
        job = pipeline.advance(settings, job, llm=llm, media=media, publisher=publisher)
        if job.state != FAILED or job.history[-1]["from"] != "new":
            break
        if attempt < WRITE_ATTEMPTS:
            pipeline.retry(settings, job)
    if job.state == "awaiting_script_approval":
        pipeline.approve(settings, job, by="the daily run")
        job = pipeline.advance(settings, job, media=media)
    if job.state == "awaiting_final_approval" and mode != "review":
        if mode == "public" and not shorts.checks_ok(job):
            return job                       # a video that failed a check never goes out unseen
        pipeline.approve(settings, job, final=True, by=f"the daily run ({mode})")
        job = pipeline.advance(settings, job, publisher=publisher)
    return job
