"""YouTube Data API v3 upload (resumable), with an OAuth refresh token.

Defaults are deliberately cautious: uploads are private unless YOUTUBE_PRIVACY says otherwise, and
every upload declares altered/synthetic content, because the presenter is an AI avatar and YouTube
requires that disclosure for realistic synthetic people.
"""
import json
import os
import urllib.parse

from .. import http
from .base import Publisher, PublishResult

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
THUMB_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId="
CHUNK = 8 * 1024 * 1024


class YouTubePublisher(Publisher):
    name = "youtube"

    def __init__(self, settings):
        missing = [k for k, v in {"YOUTUBE_CLIENT_ID": settings.youtube_client_id,
                                  "YOUTUBE_CLIENT_SECRET": settings.youtube_client_secret,
                                  "YOUTUBE_REFRESH_TOKEN": settings.youtube_refresh_token}.items() if not v]
        if missing:
            raise ValueError("YouTube publishing needs " + ", ".join(missing))
        self.s = settings

    def access_token(self):
        body = urllib.parse.urlencode({
            "client_id": self.s.youtube_client_id,
            "client_secret": self.s.youtube_client_secret,
            "refresh_token": self.s.youtube_refresh_token,
            "grant_type": "refresh_token",
        }).encode()
        _, _, raw = http.request("POST", TOKEN_URL, {"content-type": "application/x-www-form-urlencoded"}, body)
        return json.loads(raw)["access_token"]

    @staticmethod
    def metadata(title, description, tags, category_id, privacy, publish_at=None, language="en"):
        status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}
        if publish_at:
            status["privacyStatus"] = "private"   # YouTube requires private for a scheduled publish
            status["publishAt"] = publish_at
        # YouTube rejects the whole upload over angle brackets or more than 500 characters of tags
        plain = lambda t: t.replace("<", "‹").replace(">", "›")  # noqa: E731
        kept, used = [], 0
        for tag in (plain(t) for t in tags[:30]):
            used += len(tag) + 3
            if used > 500:
                break
            kept.append(tag)
        return {
            "snippet": {"title": plain(title)[:100], "description": plain(description)[:5000], "tags": kept,
                        "categoryId": category_id, "defaultLanguage": language,
                        "defaultAudioLanguage": language},
            "status": status,
        }

    def visibility(self, video_id):
        r = http.get_json(f"https://www.googleapis.com/youtube/v3/videos?part=status&id={video_id}",
                          {"authorization": f"Bearer {self.access_token()}"})
        return r["items"][0]["status"]["privacyStatus"] if r.get("items") else "gone"

    def publish(self, video_path, title, description, tags, thumbnail_path=None, publish_at=None):
        token = self.access_token()
        size = os.path.getsize(video_path)
        meta = self.metadata(title, description, tags, self.s.youtube_category_id, self.s.youtube_privacy,
                             publish_at, self.s.language)
        _, headers, _ = http.request("POST", UPLOAD_URL, {
            "authorization": f"Bearer {token}",
            "content-type": "application/json; charset=UTF-8",
            "x-upload-content-type": "video/mp4",
            "x-upload-content-length": str(size),
        }, meta)
        session = headers.get("Location") or headers.get("location")
        if not session:
            raise RuntimeError("YouTube did not return an upload session")

        video = None
        with open(video_path, "rb") as f:
            start = 0
            while start < size:
                chunk = f.read(CHUNK)
                end = start + len(chunk) - 1
                try:
                    status, _, raw = http.request("PUT", session, {
                        "authorization": f"Bearer {token}",
                        "content-type": "video/mp4",
                        "content-range": f"bytes {start}-{end}/{size}",
                    }, chunk, timeout=600)
                    video = json.loads(raw)
                except http.HTTPError as e:
                    if e.status != 308:          # 308 = "resume incomplete": send the next chunk
                        raise
                start = end + 1
        if not video or "id" not in video:
            raise RuntimeError("upload finished without a video id")

        extra = {}
        if thumbnail_path and os.path.exists(thumbnail_path):
            try:
                with open(thumbnail_path, "rb") as f:
                    http.request("POST", THUMB_URL + video["id"], {
                        "authorization": f"Bearer {token}", "content-type": "image/jpeg"}, f.read())
                extra["thumbnail"] = "set"
            except http.HTTPError as e:   # custom thumbnails need a verified channel; not fatal
                extra["thumbnail"] = f"not set: {e.status}"
        return PublishResult("youtube", video["id"], f"https://www.youtube.com/watch?v={video['id']}",
                             meta["status"]["privacyStatus"], extra)
