# Vendored: youtube-agent-skill

These files are copied unchanged from https://github.com/Jakeschincariol/youtube-agent-skill
(commit a2feb21), MIT License, Copyright (c) 2026 Jake Schincariol. See LICENSE in this folder.

Used as automatic quality gates by `ytgen/gates.py`:

| File | Gate |
| --- | --- |
| yt-script/hookscore.py + hooks.json | Hook score (5 properties, weakest-link weighted) and the 21 hook formulas |
| yt-package/title.py | Title + thumbnail-text pairing lint |
| yt-chapters/chapters.py | Chapters from the rendered video's captions, validated against YouTube's rules |
| yt-edit/deadair.py | Dead air, filler-only cues and restarted sentences in the rendered captions |

Keep the folder layout: chapters.py imports deadair.py from ../yt-edit.
