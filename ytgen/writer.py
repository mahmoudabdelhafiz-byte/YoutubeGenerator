"""Script writer: idea -> promise -> hook -> script -> title/thumbnail -> description.

Every step is gated. A hook that scores too low, a script that drifts from its length or buries the
hook, or a title that fails the lint is sent back to the model with the exact failure and rewritten.
Only when the gates pass does the job go to a person for approval, and only then to the avatar.
"""
import re

from . import gates, products


class GateFailed(RuntimeError):
    """A gate could not be passed within the allowed rewrites. The job stops before any money is spent."""


BEAT = re.compile(r"\[BEAT:[^\]]*\]\s*", re.I)
SUBSCRIBE = re.compile(r"\b(subscribe|like and|hit the bell|notification bell|smash that)\b", re.I)


def spoken(text):
    """The words the avatar actually says: stage directions removed, spacing tidied."""
    return re.sub(r"\s+", " ", BEAT.sub("", text)).strip()


def word_count(text):
    return len(re.findall(r"\b[\w'’-]+\b", spoken(text)))


def full_script_text(script):
    return "\n\n".join(s["text"] for s in script.get("sections", [])) + (
        "\n\n" + script["cta"] if script.get("cta") else "")


def _system(settings, role):
    voice = settings.voice_profile().strip()
    lang = "Write in Arabic (Modern Standard, natural spoken register)." if settings.language == "ar" else \
        "Write in English."
    base = (f"You are {role} for a YouTube channel whose videos are voiced by an AI presenter that reads "
            f"the script aloud. {lang} Write for the ear: short sentences, plain words, no headings read aloud, "
            "no emojis, no URLs spoken out.")
    if voice:
        base += "\n\nThe channel's voice profile (follow it closely):\n" + voice
    return base


# ------------------------------------------------------------------ 1. promise + hooks
def _notes(job):
    facts = products.brief(job.product)
    if not job.notes:
        return facts
    return facts + "\nReviewer notes on the previous version (apply all of them):\n- " + "\n- ".join(job.notes) + "\n"


def write_hooks(llm, settings, job):
    formulas = "\n".join(f'- {h["id"]} "{h["name"]}": {h["shape"]}  e.g. {h["example"]}'
                         for h in gates.HOOK_FORMULAS)
    data = llm.json(_system(settings, "the head writer"), f"""Video idea: {job.idea}
Audience: {job.audience or "people curious about the topic, not experts"}
Target length: {job.minutes} minutes.
{_notes(job)}
First write the PROMISE: one sentence saying what the viewer will be able to do or know by the end.
Then write 6 opening hooks (the first sentence(s) the avatar says, 9 to 24 words each). Each hook uses a
different formula from this list:
{formulas}

A strong hook is specific (a number, a name or a date), addresses the viewer as "you" early, names what
it costs them to keep doing things the current way, and opens a question it does not answer.

JSON: {{"promise": "...", "hooks": [{{"formula": "<id>", "text": "..."}}]}}""", step="hooks")
    job.promise = data.get("promise", "").strip()
    cands = [h for h in data.get("hooks", []) if h.get("text")]
    if not cands:
        raise GateFailed("the model returned no hooks")
    scored = [dict(gates.hook_gate(h["text"].strip(), settings.hook_min), requested_formula=h.get("formula", ""))
              for h in cands]
    scored.sort(key=lambda r: r["score"], reverse=True)
    best = scored[0]

    # Rewrite the best one on its weakest property until it reaches STRONG or the rounds run out.
    for rnd in range(settings.hook_rewrite_rounds):
        if best["score"] >= settings.hook_target:
            break
        data = llm.json(_system(settings, "the head writer"), f"""This opening hook scored {best["score"]}/100.
Hook: {best["text"]}
Property scores: {best["parts"]}
Weakest property: {best["weakest"]} - fix: {best["fix"]}.
Promise of the video: {job.promise}

Rewrite the hook to fix the weakest property without weakening the others. 9 to 24 words.
Give 3 alternatives. JSON: {{"hooks": ["...", "...", "..."]}}""", step=f"hook-rewrite-{rnd + 1}")
        for text in data.get("hooks", []):
            if isinstance(text, str) and text.strip():
                r = dict(gates.hook_gate(text.strip(), settings.hook_min), requested_formula="rewrite",
                         rewrite_round=rnd + 1)
                scored.append(r)
        scored.sort(key=lambda r: r["score"], reverse=True)
        best = scored[0]

    job.hooks = scored
    if best["score"] < settings.hook_min:
        raise GateFailed(f'best hook scored {best["score"]} ({best["band"]}); the floor is {settings.hook_min}. '
                         f'Weakest: {best["weakest"]} - {best["fix"]}')
    job.hook = best
    return best


# ------------------------------------------------------------------ 2. script
def check_script(script, hook_text, minutes, settings):
    problems = []
    sections = script.get("sections") or []
    if len(sections) < 3:
        problems.append(f"{len(sections)} sections - write at least 3 (they become the chapters)")
    for s in sections:
        if not s.get("title") or not s.get("text"):
            problems.append("every section needs a title and text")
            break
        if word_count(s["text"]) < 25:
            problems.append(f'section "{s["title"]}" is only {word_count(s["text"])} words - at least 25')
    text = full_script_text(script)
    words = word_count(text)
    target = round(minutes * settings.words_per_minute)
    lo, hi = round(target * (1 - settings.length_tolerance)), round(target * (1 + settings.length_tolerance))
    if not lo <= words <= hi:
        problems.append(f"{words} spoken words; for {minutes} min at {settings.words_per_minute} wpm write "
                        f"{lo}-{hi} (aim for {target})")
    first = spoken(sections[0]["text"]) if sections else ""
    if not _norm(first).startswith(_norm(hook_text)):
        problems.append("the first section must open with the approved hook, word for word")
    opening = " ".join(spoken(text).split()[:60])
    if SUBSCRIBE.search(opening):
        problems.append("no subscribe/like ask in the first 60 words - earn it first")
    return {"ok": not problems, "problems": problems, "words": words, "target_words": target,
            "estimated_seconds": round(words / settings.words_per_minute * 60)}


def _norm(t):
    return " ".join(re.sub(r"[^\w\s]", "", t.lower()).split())


def write_script(llm, settings, job, max_attempts=3):
    target = round(job.minutes * settings.words_per_minute)
    feedback = ""
    for attempt in range(1, max_attempts + 1):
        script = llm.json(_system(settings, "the script writer"), f"""Write the full script.
Idea: {job.idea}
Promise (deliver this by the end): {job.promise}
Approved hook (the video's first words, verbatim): {job.hook["text"]}
Length: {job.minutes} minutes = about {target} spoken words at {settings.words_per_minute} wpm.

Rules:
- Section 1 starts with the hook exactly as written, then sets up what the viewer will get.
- 4 to 7 sections. Each section title is short (2-5 words) and becomes a YouTube chapter.
- Re-hook at each section change: give a reason to keep watching.
- You may add [BEAT: ...] stage notes for the editor; the avatar will not say them.
- No subscribe or like request before the value is delivered. Put one short call to action in "cta".
{_notes(job)}{feedback}
JSON: {{"sections": [{{"title": "...", "text": "..."}}], "cta": "..."}}""", step=f"script-{attempt}")
        check = check_script(script, job.hook["text"], job.minutes, settings)
        job.script_checks.append({"attempt": attempt, **check})
        if check["ok"]:
            job.script = script
            return script
        feedback = "\nYour previous draft failed these checks - fix every one:\n- " + "\n- ".join(check["problems"])
    raise GateFailed("script failed its checks after %d attempts: %s" % (max_attempts, "; ".join(check["problems"])))


# ------------------------------------------------------------------ 3. title + thumbnail
def write_package(llm, settings, job, max_attempts=2):
    feedback, results = "", []
    for attempt in range(1, max_attempts + 1):
        data = llm.json(_system(settings, "the packaging editor"), f"""Write 6 title + thumbnail-text pairs.
Promise: {job.promise}
Hook: {job.hook["text"]}
Section titles: {[s["title"] for s in job.script["sections"]]}

Title rules: under 60 characters, subject in the first three words, carries a number, name or date,
at most two all-caps words. Thumbnail text: 1-3 words that say what the title does NOT (no shared words).
{feedback}
JSON: {{"options": [{{"title": "...", "thumbnail_text": "..."}}]}}""", step=f"package-{attempt}")
        for o in data.get("options", []):
            if o.get("title"):
                results.append(dict(gates.title_gate(o["title"], o.get("thumbnail_text") or "", settings.title_min),
                                    attempt=attempt))
        passing = sorted((r for r in results if r["ok"]), key=lambda r: r["score"], reverse=True)
        if passing:
            job.packages = sorted(results, key=lambda r: r["score"], reverse=True)
            job.package = passing[0]
            return passing[0]
        worst = sorted({i["message"] for r in results for i in r["issues"]})[:8]
        feedback = "\nNone of the previous options passed. Problems found:\n- " + "\n- ".join(worst)
    job.packages = sorted(results, key=lambda r: r["score"], reverse=True)
    raise GateFailed("no title/thumbnail pair passed the lint")


# ------------------------------------------------------------------ 4. description, tags, chapters
def estimate_chapters(job, settings):
    t, chapters = 0.0, []
    for s in job.script["sections"]:
        chapters.append({"start": round(t), "title": s["title"].strip()})
        t += word_count(s["text"]) / settings.words_per_minute * 60
    duration = t + word_count(job.script.get("cta", "")) / settings.words_per_minute * 60
    chapters = gates.merge_short_chapters(chapters, duration)
    return chapters, duration


def write_seo(llm, settings, job):
    short = job.format == "short"
    disclosure = ("Say that the footage and voice are AI-generated. End with 3 relevant hashtags, one of them #Shorts."
                  if short else "Mention that the presenter is an AI avatar.")
    if job.product:
        disclosure += f" Name {job.product['name']} once. Do not write any web address (it is added automatically)."
    data = llm.json(_system(settings, "the YouTube SEO editor"), f"""Write the upload metadata.
Title: {job.package["title"]}
Promise: {job.promise}
Script summary (section titles): {[s["title"] for s in job.script["sections"]]}
{products.brief(job.product)}
- description: 2 short paragraphs. The first 150 characters must work alone in search results and
  restate the promise with the main search phrase. No chapter list.
  {disclosure}
- tags: 8-15 search phrases people actually type.
- queries: the 3 search queries this video should rank for.
JSON: {{"description": "...", "tags": ["..."], "queries": ["..."]}}""", step="seo")
    chapters, duration = estimate_chapters(job, settings)
    if short:
        chapters = []            # YouTube ignores chapters on a video this short
    job.chapters = chapters
    job.seo = {
        "description": (data.get("description") or "").strip(),
        "tags": [t.strip() for t in data.get("tags", []) if isinstance(t, str) and t.strip()][:15],
        "queries": data.get("queries", [])[:3],
        "estimated_seconds": round(duration),
        "chapters_check": gates.chapters_gate(chapters, duration),
    }
    return job.seo


def avatar_text(job):
    """Everything the avatar says, in order, as one string."""
    return spoken(full_script_text(job.script))


def final_description(job):
    parts = [job.seo.get("description", "")]
    if job.product:
        parts.append(f"{job.product['name']}: https://{job.product['url']}")
    if job.chapters and gates.chapters_gate(job.chapters, job.render.get("duration") or
                                            job.seo.get("estimated_seconds", 0))["ok"]:
        parts.append(gates.chapters_block(job.chapters))
    return "\n\n".join(p for p in parts if p).strip()
