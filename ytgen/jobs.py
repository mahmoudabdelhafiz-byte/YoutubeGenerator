"""A job is one video: a folder under jobs/ with job.json holding its state and every artifact."""
import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

# Each job moves forward through these states. Two of them wait for a person.
STATES = [
    "new",
    "awaiting_script_approval",   # human gate 1: before paying for the avatar render
    "script_approved",
    "rendering",
    "awaiting_final_approval",    # human gate 2: before anything is published
    "final_approved",
    "published",
]
FAILED = "failed"


@dataclass
class Job:
    id: str
    idea: str
    audience: str = ""
    minutes: float = 8.0
    language: str = "en"
    format: str = "long"                               # long (avatar) | short (vertical, generated clips)
    product: dict = field(default_factory=dict)        # the product promoted, as it was in products.json
    daily: str = ""                                    # YYYY-MM-DD when made by the daily run
    state: str = "new"
    notes: list = field(default_factory=list)          # reviewer notes fed back into the rewrite
    promise: str = ""
    hooks: list = field(default_factory=list)          # every candidate with its score
    hook: dict = field(default_factory=dict)           # the chosen one
    script: dict = field(default_factory=dict)         # {"sections": [{"title","text"}], "cta"}
    script_checks: list = field(default_factory=list)
    packages: list = field(default_factory=list)       # every title/thumbnail option with its lint
    package: dict = field(default_factory=dict)        # the chosen one
    seo: dict = field(default_factory=dict)            # {"description","tags","queries"}
    chapters: list = field(default_factory=list)
    render: dict = field(default_factory=dict)         # provider job id, urls, local files
    render_checks: dict = field(default_factory=dict)
    publish: dict = field(default_factory=dict)
    history: list = field(default_factory=list)
    error: str = ""

    # ---- persistence ----
    def folder(self, root: Path) -> Path:
        return Path(root) / self.id

    def save(self, root: Path):
        d = self.folder(root)
        d.mkdir(parents=True, exist_ok=True)
        (d / "job.json").write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, root: Path, job_id: str) -> "Job":
        data = json.loads((Path(root) / job_id / "job.json").read_text(encoding="utf-8"))
        return cls(**data)

    def move(self, state: str, note: str = ""):
        self.history.append({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "from": self.state, "to": state, "note": note})
        self.state = state


def new_job_id(idea: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", idea.lower()).strip("-")[:40].strip("-") or "video"
    return f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}"


def list_jobs(root: Path):
    root = Path(root)
    if not root.exists():
        return []
    out = []
    for d in sorted(root.iterdir()):
        if (d / "job.json").exists():
            out.append(Job.load(root, d.name))
    return out
