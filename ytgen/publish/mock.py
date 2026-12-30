import hashlib

from .base import Publisher, PublishResult


class MockPublisher(Publisher):
    """Records what would be uploaded instead of uploading it."""
    name = "mock"

    def __init__(self, settings):
        self.s = settings
        self.uploads = []

    def publish(self, video_path, title, description, tags, thumbnail_path=None, publish_at=None):
        vid = "mock" + hashlib.sha1(f"{video_path}{title}".encode()).hexdigest()[:8]
        self.uploads.append({"video": str(video_path), "title": title, "description": description, "tags": tags,
                             "publish_at": publish_at})
        return PublishResult("mock", vid, f"mock://youtube/{vid}", self.s.youtube_privacy)

    def visibility(self, video_id):
        return getattr(self, "now", {}).get(video_id, self.s.youtube_privacy)
