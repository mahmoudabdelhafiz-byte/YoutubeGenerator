"""Command line.

    python -m ytgen new "How container terminals plan a vessel" --minutes 8
    python -m ytgen run <job>              # writes + gates, then stops for your approval
    python -m ytgen approve <job>          # script approved -> run renders the avatar video
    python -m ytgen approve <job> --final [--at 2026-12-10T15:00:00Z]
    python -m ytgen reject <job> "make the hook about cost, not speed"
    python -m ytgen new "Why your cache lies to you" --short --run
    python -m ytgen daily                  # today's Short, start to finish (for cron)
    python -m ytgen share                  # post approved Shorts to Facebook and Instagram (hourly cron)
    python -m ytgen retry <job>            # continue a failed job without repaying for finished parts
    python -m ytgen status [<job>]
    python -m ytgen check-hook "your hook text"     # the gates on their own
    python -m ytgen check-title "title" "THUMB TEXT"
"""
import argparse
import json
import sys

from . import daily, gates, pipeline, share
from .config import Settings, load_dotenv
from .jobs import Job, list_jobs


def _job(settings, ref):
    jobs = list_jobs(settings.jobs_dir)
    match = [j for j in jobs if j.id == ref] or [j for j in jobs if j.id.startswith(ref) or ref in j.id]
    if len(match) != 1:
        raise SystemExit(f"no single job matches '{ref}' ({len(match)} found)")
    return Job.load(settings.jobs_dir, match[0].id)


def _print_job(settings, job):
    print(f"{job.id}\n  state: {job.state}")
    if job.hook:
        print(f"  hook:  {job.hook['score']} {job.hook['band']}  {job.hook['text']}")
    if job.package:
        print(f"  title: {job.package['score']}  {job.package['title']}  [{job.package['thumbnail_text']}]")
    if job.publish.get("url"):
        print(f"  url:   {job.publish['url']}")
    for name, x in job.publish.get("shares", {}).items():
        note = {"shared": x.get("url", ""), "failed": x.get("error", ""),
                "check": "may be live, look before reposting: " + x.get("error", "")}[x["state"]]
        print(f"  {name}: {x['state']} {note}")
    if job.error:
        print(f"  error: {job.error}")
    review = job.folder(settings.jobs_dir) / "review.md"
    if review.exists():
        print(f"  review: {review}")


def main(argv=None):
    load_dotenv()
    p = argparse.ArgumentParser(prog="ytgen", description="Gated AI-avatar YouTube videos")
    sub = p.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="create a job from an idea")
    n.add_argument("idea")
    n.add_argument("--minutes", type=float, default=8.0)
    n.add_argument("--audience", default="")
    n.add_argument("--short", action="store_true", help="vertical Short with generated clips")
    n.add_argument("--run", action="store_true", help="write the script straight away")
    r = sub.add_parser("run", help="move a job forward until it needs you")
    r.add_argument("job")
    r.add_argument("--no-wait", action="store_true", help="do not wait for the render to finish")
    d = sub.add_parser("daily", help="make today's Short, unattended")
    d.add_argument("--topic", help="use this idea instead of the topics file")
    d.add_argument("--product", help="promote this product today instead of the next in turn")
    sub.add_parser("share", help="post Shorts that are now public on YouTube to Facebook and Instagram")
    rt = sub.add_parser("retry", help="continue a failed job from where it stopped")
    rt.add_argument("job")
    a = sub.add_parser("approve")
    a.add_argument("job")
    a.add_argument("--final", action="store_true", help="approve the rendered video for publishing")
    a.add_argument("--at", help="schedule the publish (RFC 3339, e.g. 2026-12-10T15:00:00Z)")
    a.add_argument("--run", action="store_true", help="continue immediately after approving")
    rj = sub.add_parser("reject")
    rj.add_argument("job")
    rj.add_argument("note")
    s = sub.add_parser("status")
    s.add_argument("job", nargs="?")
    s.add_argument("--json", action="store_true")
    h = sub.add_parser("check-hook")
    h.add_argument("text")
    t = sub.add_parser("check-title")
    t.add_argument("title")
    t.add_argument("thumbnail", nargs="?", default="")
    args = p.parse_args(argv)
    settings = Settings()
    job = None

    if args.cmd == "check-hook":
        r = gates.hook_gate(args.text, settings.hook_min)
        print(json.dumps(r, indent=2, ensure_ascii=False))
        return 0 if r["ok"] else 1
    if args.cmd == "check-title":
        r = gates.title_gate(args.title, args.thumbnail, settings.title_min)
        print(json.dumps(r, indent=2, ensure_ascii=False))
        return 0 if r["ok"] else 1

    if args.cmd == "new":
        job = pipeline.create(settings, args.idea, args.minutes, args.audience, short=args.short)
        if args.run:
            job = pipeline.advance(settings, job)
        _print_job(settings, job)
    elif args.cmd == "daily":
        try:
            job = daily.run(settings, topic=args.topic, product=args.product)
        except (RuntimeError, ValueError, OSError) as e:
            print(f"daily run stopped: {e}", file=sys.stderr)
            return 1
        _print_job(settings, job)
        for claim in job.script.get("claims", []):
            print(f"  check: {claim}")
    elif args.cmd == "share":
        try:
            with daily.locked(settings):
                jobs = share.run(settings)
        except daily.Busy:
            return 0
        except (RuntimeError, ValueError, OSError) as e:
            print(f"share stopped: {e}", file=sys.stderr)
            return 1
        for j in jobs:
            _print_job(settings, j)
        return 1 if any(x["state"] != "shared" for j in jobs for x in j.publish["shares"].values()) else 0
    elif args.cmd == "retry":
        try:
            job = pipeline.advance(settings, pipeline.retry(settings, _job(settings, args.job)))
        except pipeline.NotReady as e:
            print(e, file=sys.stderr)
            return 2
        _print_job(settings, job)
    elif args.cmd == "run":
        job = pipeline.advance(settings, _job(settings, args.job), wait=not args.no_wait)
        _print_job(settings, job)
    elif args.cmd == "approve":
        try:
            job = pipeline.approve(settings, _job(settings, args.job), final=args.final, publish_at=args.at)
        except pipeline.NotReady as e:
            print(e, file=sys.stderr)
            return 2
        if args.run:
            job = pipeline.advance(settings, job)
        _print_job(settings, job)
    elif args.cmd == "reject":
        job = pipeline.reject(settings, _job(settings, args.job), args.note)
        _print_job(settings, job)
    elif args.cmd == "status":
        jobs = [_job(settings, args.job)] if args.job else list_jobs(settings.jobs_dir)
        if args.json:
            print(json.dumps([{"id": j.id, "state": j.state, "error": j.error} for j in jobs], indent=2))
        for j in ([] if args.json else jobs):
            _print_job(settings, j)
        if not jobs and not args.json:
            print("no jobs yet - start one with: python -m ytgen new \"your idea\"")
    return 1 if job is not None and job.state == "failed" else 0
