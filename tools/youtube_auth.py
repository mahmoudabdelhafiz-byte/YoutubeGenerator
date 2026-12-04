"""One-time: get a YouTube refresh token for YOUTUBE_REFRESH_TOKEN.

1. In Google Cloud Console, enable "YouTube Data API v3" and create an OAuth client of type
   "Desktop app". Put its id and secret in .env as YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET.
2. Run:  python tools/youtube_auth.py
3. Open the printed link, sign in with the channel's Google account, allow access.
4. Copy the printed refresh token into .env.
"""
import http.server
import json
import os
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ytgen.config import load_dotenv  # noqa: E402

PORT = 8765
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube"


def main():
    load_dotenv()
    cid, secret = os.environ.get("YOUTUBE_CLIENT_ID"), os.environ.get("YOUTUBE_CLIENT_SECRET")
    if not cid or not secret:
        sys.exit("Set YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET in .env first.")
    redirect = f"http://127.0.0.1:{PORT}"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent"})
    print("Open this link and allow access:\n\n" + url + "\n")
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got["code"] = (q.get("code") or [""])[0]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Done. You can close this tab.")

        def log_message(self, *a):
            pass

    http.server.HTTPServer(("127.0.0.1", PORT), H).handle_request()
    if not got.get("code"):
        sys.exit("No code received.")
    body = urllib.parse.urlencode({"code": got["code"], "client_id": cid, "client_secret": secret,
                                   "redirect_uri": redirect, "grant_type": "authorization_code"}).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", body) as r:
        tok = json.loads(r.read())
    print("YOUTUBE_REFRESH_TOKEN=" + tok.get("refresh_token", "(none returned - revoke the app and retry)"))


if __name__ == "__main__":
    main()
