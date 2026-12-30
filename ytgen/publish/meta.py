"""Facebook Page Reels and Instagram Reels through Meta's Graph API.

Neither has a private stage we can use for review, so these run only after a video is approved (share.py).
One Page access token serves both: the Instagram professional account must be linked to the Page.
"""
import time
from pathlib import Path

from .. import http

VERSION = "v27.0"
GRAPH = f"https://graph.facebook.com/{VERSION}"


class Uncertain(RuntimeError):
    """The publish request was sent and no answer came back: it may or may not be live."""


class _Meta:
    name = account = ""

    def __init__(self, settings, poll_seconds=10, timeout_seconds=900):
        self.id, self.token = getattr(settings, self.account), settings.meta_page_token
        if not self.id or not self.token:
            raise ValueError(f"{self.name} needs {self.account.upper()} and META_PAGE_TOKEN")
        self.poll, self.timeout = poll_seconds, timeout_seconds

    def _post(self, path, body):
        return http.post_json(f"{GRAPH}/{path}", body, {"authorization": f"Bearer {self.token}"})

    def _get(self, path):
        return http.get_json(f"{GRAPH}/{path}", {"authorization": f"Bearer {self.token}"})

    def _upload(self, url, video):
        data = Path(video).read_bytes()
        http.request("POST", url, {"authorization": f"OAuth {self.token}", "offset": "0",
                                   "file_size": str(len(data)), "content-type": "application/octet-stream"},
                     data, timeout=600)

    def _publish(self, path, body):
        try:
            return self._post(path, body)
        except http.HTTPError as e:
            if e.status < 500:
                raise                        # a clear refusal: nothing was published
            raise Uncertain(str(e)) from e
        except OSError as e:
            raise Uncertain(str(e)) from e


class Facebook(_Meta):
    name, account = "facebook", "facebook_page_id"

    def share(self, video, caption):
        start = self._post(f"{self.id}/video_reels", {"upload_phase": "start"})
        self._upload(start["upload_url"], video)
        self._publish(f"{self.id}/video_reels", {"upload_phase": "finish", "video_id": start["video_id"],
                                                 "video_state": "PUBLISHED", "description": caption})
        return {"id": start["video_id"], "url": f"https://www.facebook.com/reel/{start['video_id']}"}


class Instagram(_Meta):
    name, account = "instagram", "instagram_user_id"

    def share(self, video, caption):
        box = self._post(f"{self.id}/media", {"media_type": "REELS", "upload_type": "resumable",
                                              "caption": caption[:2200], "is_ai_generated": True})
        self._upload(box.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{VERSION}/{box['id']}", video)
        deadline = time.time() + self.timeout
        while True:
            r = self._get(f"{box['id']}?fields=status_code,status")
            if r.get("status_code") == "FINISHED":
                break
            if r.get("status_code") in ("ERROR", "EXPIRED") or time.time() > deadline:
                raise RuntimeError(f"Instagram did not accept the video: {r.get('status') or r.get('status_code')}")
            time.sleep(self.poll)
        media = self._publish(f"{self.id}/media_publish", {"creation_id": box["id"]})["id"]
        try:
            url = self._get(f"{media}?fields=permalink").get("permalink", "")
        except (OSError, RuntimeError):      # it is live; only the link is missing
            url = ""
        return {"id": media, "url": url}


class MockShare:
    def __init__(self, name):
        self.name, self.posts = name, []

    def share(self, video, caption):
        self.posts.append((str(video), caption))
        return {"id": f"mock-{len(self.posts)}", "url": f"mock://{self.name}/{len(self.posts)}"}


def get_sharers(settings):
    kinds = {"facebook": Facebook, "instagram": Instagram}
    out = []
    for name in (n.strip().lower() for n in settings.share_to.split(",")):
        if not name:
            continue
        if name == "mock":
            out += [MockShare("facebook"), MockShare("instagram")]
        elif name in kinds:
            out.append(kinds[name](settings))
        else:
            raise ValueError(f"unknown platform in YTGEN_SHARE_TO: {name} (use facebook, instagram or mock)")
    return out
