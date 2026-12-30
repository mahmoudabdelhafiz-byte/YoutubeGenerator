from dataclasses import dataclass, field


@dataclass
class PublishResult:
    platform: str
    id: str
    url: str
    privacy: str
    extra: dict = field(default_factory=dict)


class Publisher:
    name = "base"

    def publish(self, video_path, title, description, tags, thumbnail_path=None, publish_at=None) -> PublishResult:
        raise NotImplementedError

    def visibility(self, video_id) -> str:
        """public | private | unlisted | gone"""
        raise NotImplementedError
