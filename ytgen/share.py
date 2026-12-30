"""Post finished Shorts to Facebook and Instagram once the YouTube copy is public.

Making the private upload public in YouTube Studio is the approval. `python -m ytgen share` (hourly cron)
notices it and posts the same file. Deleting the YouTube copy means the video is never shared.
"""
import re
import time

from . import writer
from .jobs import list_jobs
from .publish import get_publisher
from .publish.meta import Uncertain, get_sharers

MAX_TRIES = 3


def caption(job):
    text = re.sub(r"#shorts\b", "#Reels", writer.final_description(job), flags=re.I)
    return f'{job.package["title"]}\n\n{text}'


def share_job(settings, job, sharers):
    """Post to every platform that does not have this video yet. Each result is saved at once."""
    done = job.publish.setdefault("shares", {})
    for s in sharers:
        old = done.get(s.name, {})
        if old.get("state") in ("shared", "check") or old.get("tries", 0) >= MAX_TRIES:
            continue
        entry = {"tries": old.get("tries", 0) + 1, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        # saved before posting: if the process dies half way, the next run must not post it again
        done[s.name] = {**entry, "state": "check", "error": "interrupted while posting"}
        job.save(settings.jobs_dir)
        try:
            entry.update(state="shared", **s.share(job.folder(settings.jobs_dir) / "video.mp4", caption(job)))
        except Uncertain as e:
            entry.update(state="check", error=str(e)[:300])
        except (RuntimeError, OSError, KeyError) as e:
            entry.update(state="failed", error=str(e)[:300])
        done[s.name] = entry
        job.save(settings.jobs_dir)
    return done


def pending(job, sharers):
    done = job.publish.get("shares", {})
    return [s for s in sharers if done.get(s.name, {}).get("state") not in ("shared", "check")
            and done.get(s.name, {}).get("tries", 0) < MAX_TRIES]


def run(settings, publisher=None, sharers=None):
    sharers = get_sharers(settings) if sharers is None else sharers
    if not sharers:
        raise ValueError("set YTGEN_SHARE_TO=facebook,instagram first")
    shared = []
    for job in list_jobs(settings.jobs_dir):
        if job.format != "short" or job.state != "published" or job.publish.get("withdrawn") \
                or not pending(job, sharers):
            continue
        publisher = publisher or get_publisher(settings)
        visibility = publisher.visibility(job.publish["id"])
        if visibility == "gone":
            job.publish["withdrawn"] = True
            job.save(settings.jobs_dir)
        elif visibility == "public":
            share_job(settings, job, sharers)
            shared.append(job)
    return shared
