"""A scripted stand-in for the model, so the whole pipeline runs offline and deterministically."""

HOOK = "You lose 40 minutes a shift to one yard number nobody checks. But why does almost every terminal miss it?"
WEAK_HOOK = "In this video we will talk about yard planning."


def section(title, n_words, lead=""):
    filler = ("Every move in the yard costs time and money and the plan decides how many of those moves "
              "you make before the truck even arrives at the gate today ").split()
    words = (lead.split() if lead else [])
    i = 0
    while len(words) < n_words:
        words.append(filler[i % len(filler)])
        i += 1
    return {"title": title, "text": " ".join(words[:n_words]) + "."}


def good_script(hook=HOOK, words_per_section=(40, 40, 40, 30)):
    titles = ["Why plans fail", "The one number", "Fixing the plan", "What changes"]
    secs = [section(titles[0], words_per_section[0], hook + " [BEAT: cut to yard map]")]
    leads = ["Here is the number that matters.", "Now fix it in three steps.", "So what changes on Monday?"]
    secs += [section(t, n, lead) for t, n, lead in zip(titles[1:], words_per_section[1:], leads)]
    return {"sections": secs, "cta": "If this saved you a shift, follow for the next one."}


def short_script(hook=HOOK):
    return {"sections": [
        {"title": "Hook", "text": hook, "visual": "Slow push over a container yard at dawn."},
        {"title": "Insight", "text": "Every buried box forces extra crane moves, and each of those moves delays the truck "
                                     "that is waiting behind it in the lane.", "visual": "A crane lifts one container."},
        {"title": "Do this", "text": "So count the buried boxes first, then plan the stack around whatever leaves "
                                     "the yard earliest tomorrow morning.", "visual": "An empty lane opens up."}],
        "claims": ["Buried boxes force extra moves"]}


class FakeLLM:
    def __init__(self, hooks=None, rewrites=None, scripts=None, packages=None):
        self.hooks = hooks or [HOOK, WEAK_HOOK]
        self.rewrites = rewrites or []
        self.scripts = list(scripts or [good_script()])
        self.packages = list(packages or [[
            {"title": "Yard Planning: The 1 Number That Saves 40 Minutes", "thumbnail_text": "NOBODY CHECKS"},
            {"title": "the yard", "thumbnail_text": "the yard plan explained for everyone today"},
        ]])
        self.calls = []

    def json(self, system, user, step=""):
        self.calls.append((step, user))
        if step == "hooks":
            return {"promise": "You will know the one yard number to check before every shift.",
                    "hooks": [{"formula": "cost", "text": h} for h in self.hooks]}
        if step.startswith("hook-rewrite"):
            return {"hooks": self.rewrites.pop(0) if self.rewrites else []}
        if step == "topic":
            return {"topic": "why caches go stale" if "This video is for" not in user
                    else f"angle {sum(c[0] == 'topic' for c in self.calls)} {len(user)}"}
        if step.startswith("short-script"):
            script = short_script()
            if "This video is for" in user:
                name = user.split("This video is for ")[1].split(",")[0]
                script["sections"][2]["text"] += f" {name} can help."
            return script
        if step.startswith("script"):
            return self.scripts.pop(0) if len(self.scripts) > 1 else self.scripts[0]
        if step.startswith("package"):
            return {"options": self.packages.pop(0) if len(self.packages) > 1 else self.packages[0]}
        if step == "seo":
            return {"description": "The one yard planning number that saves 40 minutes a shift. Presented by an AI avatar.",
                    "tags": ["yard planning", "container terminal"], "queries": ["yard planning", "terminal kpi", "rehandles"]}
        raise AssertionError(f"unexpected step {step}")
