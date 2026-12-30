# YoutubeGenerator

An agent that turns a video idea into a published YouTube video presented by an AI avatar — and
refuses to spend render credits on a weak script.

```
idea ─▶ promise ─▶ 6 hooks ─▶ HOOK GATE ─▶ script ─▶ SCRIPT GATE ─▶ title+thumbnail ─▶ TITLE GATE ─▶ description + chapters
                     ▲  rewrite weakest property │      ▲ rewrite with reasons │        ▲ rewrite with lint issues │
                     └───────────────────────────┘      └──────────────────────┘        └──────────────────────────┘
   ─▶ ✋ you approve the script ─▶ avatar render (HeyGen) ─▶ DEAD-AIR + CHAPTER GATES on the real captions
   ─▶ ✋ you approve the video ─▶ upload to YouTube (private by default, AI disclosure on)
```

## The quality gates

The gates are the scoring tools from [youtube-agent-skill](https://github.com/Jakeschincariol/youtube-agent-skill)
(MIT), vendored unchanged under `ytgen/vendor/` — see `NOTICE.md` there.

| Gate | Tool | Passes when | On failure |
|---|---|---|---|
| Hook | `hookscore.py` | score ≥ 55 (target 72 = STRONG) across specificity, address, stakes, curiosity, brevity | the best hook is rewritten on its **weakest property** using the tool's fix hint, up to 2 rounds; still under 55 → job stops before the script is written |
| Script | built in | opens with the approved hook verbatim · length within ±15 % of minutes × 150 wpm · ≥ 3 sections of ≥ 25 words · no subscribe ask in the first 60 words | sent back to the model with every failed check listed, up to 3 drafts |
| Title + thumbnail | `title.py` | lint score ≥ 70 and none of: over length, ALL-CAPS spam, thumbnail repeating title words, thumbnail over 4 words | 6 new options with the issues listed |
| Chapters | YouTube's rules | ≥ 3 chapters, first at 0:00, each ≥ 10 s | short chapters are folded into the previous one so the block is never silently ignored |
| Dead air | `deadair.py` | no gap over 1.5 s in the rendered captions | flagged in the review before you approve publishing |

After the render, chapters are re-timed to where each section really starts in the avatar's captions,
and `chapters.py` runs on the same captions as a second opinion.

## Quick start

Python 3.9+ and nothing else (standard library only). `ffmpeg` is optional (used by the mock renderer).

```bash
cp .env.example .env                       # add ANTHROPIC_API_KEY
cp templates/voice.example.md voice.md     # describe how the channel talks

python -m ytgen new "How a container terminal decides where your box goes" --minutes 8 --run
# -> jobs/<id>/review.md : hook + scores, script, title options, description, chapters

python -m ytgen approve <id> --run         # renders the avatar video, checks dead air + chapters
python -m ytgen approve <id> --final --run # uploads (private unless YOUTUBE_PRIVACY says otherwise)
```

Other commands:

```bash
python -m ytgen reject <id> "lead with the cost, not the technology"   # rewrite with your note
python -m ytgen status
python -m ytgen run <id> --no-wait                 # check a long render without blocking
python -m ytgen approve <id> --final --at 2026-12-10T15:00:00Z   # scheduled publish
python -m ytgen check-hook "your hook"             # any gate on its own
python -m ytgen check-title "Your title" "THUMB TEXT"
```

Start with `YTGEN_AVATAR_PROVIDER=mock` and `YTGEN_PUBLISHER=mock` to run the whole loop for free.
Then switch to `heygen` (set the API key, avatar id and voice id) and `youtube`
(run `python tools/youtube_auth.py` once for the refresh token).

## Daily Shorts

`python -m ytgen daily` makes one vertical Short of about 27 seconds: topic, gated script, one AI
narrator (Gemini TTS), three generated clips (Gemini Omni), burned-in captions, SEO text, upload.
It needs `ffmpeg` with libass.

1. Try it free: `YTGEN_SHORT_PROVIDER=mock` and `YTGEN_PUBLISHER=mock` (only the script writer is called).
2. Set `GEMINI_API_KEY` from a project with billing on, and `YTGEN_SHORT_PROVIDER=gemini`.
   This is the paid API: Google Flow has no API, and Flow / AI Pro credits do not work here.
3. Set `YTGEN_PUBLISHER=youtube` and run `python tools/youtube_auth.py` once. Move the OAuth app from
   "Testing" to "In production" first, or Google expires the refresh token after 7 days.
4. Edit `products.json`. Each day promotes the product that has waited longest, with a new angle.
   The writer may use only the facts listed there, so keep them true and public. `--product "Unifyri"`
   overrides the turn. Without the file, ideas come from `topics.txt`, then from `YTGEN_CHANNEL_TOPIC`.
5. Schedule it on a server that keeps the `jobs/` folder between runs:

```cron
0 9 * * * cd /path/to/YoutubeGenerator && python3 -m ytgen daily >> daily.log 2>&1
30 * * * * cd /path/to/YoutubeGenerator && python3 -m ytgen share >> daily.log 2>&1
```

| `YTGEN_DAILY_UPLOAD` | What happens |
|---|---|
| `review` | stops with the finished file on disk; pauses after 3 unreviewed videos |
| `private` (default) | uploads as private; watch it in YouTube Studio and make it public there |
| `public` | publishes with no human check, unless a render check fails |

### Facebook and Instagram

Set `YTGEN_SHARE_TO=facebook,instagram`. Instagram has no private stage, so your approval on YouTube
covers all three: make the video public in YouTube Studio and the hourly `share` run posts the same file
to the Facebook Page and Instagram. Delete it on YouTube and it is never shared. In `public` mode it is
shared straight after the YouTube upload.

You need a Facebook Page, an Instagram professional account linked to it, and a Meta app (Facebook Login
for Business) whose admin manages both. Give the token `pages_show_list`, `pages_read_engagement`,
`pages_manage_posts`, `instagram_basic` and `instagram_content_publish`, and use a long-lived Page token.
Posts made while the app is in Development mode are visible only to people with a role on it.

If a post fails it is tried three times. If Meta never answered, it is marked `check` and not repeated,
because it may already be live; `python -m ytgen status` shows these.

Money: 27-30 s of 720p clips is about $2 a video (Dec 2026 prices). The voice is made first, and no clip
is bought if the video would run too long or cost more than `YTGEN_SHORT_MAX_COST`. Finished clips are
kept, so `daily` again or `retry <id>` pays only for what is missing.

The script model lists the facts it relied on; they are printed and kept in `review.md`. Check them.

## Layout

```
ytgen/
  writer.py        promise, hooks, script, package, SEO — each behind its gate
  gates.py         wraps the vendored tools; returns ok + reasons
  pipeline.py      state machine and the review file
  shorts.py        Short script gate, voice, clips, captions, assembly
  gemini.py        Gemini TTS + Omni client, and the free mock
  daily.py         one Short a day, for cron
  products.py      whose turn it is, and the only facts the writer may use
  share.py         Facebook and Instagram, once YouTube is public
  avatar/          heygen.py (scene splitting, captions on), mock.py
  publish/         youtube.py (resumable upload, synthetic-media flag), meta.py (Reels), mock.py
  vendor/youtube_agent_skill/   hookscore, hooks.json, title, chapters, deadair (MIT)
templates/voice.example.md
tools/youtube_auth.py
tests/             offline tests with a scripted model and the mocks
```

Each job lives in `jobs/<id>/`: `job.json` (every candidate and score), `review.md`, `video.mp4`,
`captions.srt`, `thumbnail.jpg`.

## Policy notes

- Every upload sets `containsSyntheticMedia: true`: the presenter is an AI avatar.
- Long videos: nothing renders without script approval; nothing publishes without final approval.
- Daily Shorts approve their own script. They go public unattended only with `YTGEN_DAILY_UPLOAD=public`.
- Uploads default to private. Use the avatar and voice you have the rights to.

## Roadmap

- Shorts cut from the strongest section of a long video
- TikTok and LinkedIn publishers
- Thumbnail image generation and upload (the text is already gated)
- Retention review from YouTube Analytics feeding back into the hook and script prompts
- Arabic hook formulas and scoring

## Tests

```bash
python -m unittest discover -s tests -t .
```
