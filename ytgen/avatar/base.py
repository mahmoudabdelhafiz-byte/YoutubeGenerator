from dataclasses import dataclass, field


@dataclass
class RenderResult:
    provider: str
    render_id: str
    status: str                 # submitted | processing | completed | failed
    video_url: str = ""
    thumbnail_url: str = ""
    captions_url: str = ""
    duration: float = 0.0
    error: str = ""
    extra: dict = field(default_factory=dict)


class AvatarProvider:
    name = "base"

    def submit(self, sections: list, title: str) -> RenderResult:
        """Start a render of the spoken sections (stage notes already removed). Returns quickly with a render_id."""
        raise NotImplementedError

    def status(self, render_id: str) -> RenderResult:
        raise NotImplementedError

    def download(self, url: str, dest) -> None:
        raise NotImplementedError
