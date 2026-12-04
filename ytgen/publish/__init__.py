"""Publishers. Each takes a finished, approved job and puts the video on a platform."""
from .base import Publisher, PublishResult  # noqa: F401


def get_publisher(settings):
    name = settings.publisher.lower()
    if name == "youtube":
        from .youtube import YouTubePublisher
        return YouTubePublisher(settings)
    if name == "mock":
        from .mock import MockPublisher
        return MockPublisher(settings)
    raise ValueError(f"unknown publisher: {settings.publisher} (use youtube or mock)")
