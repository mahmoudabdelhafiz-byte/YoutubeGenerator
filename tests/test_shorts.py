import base64
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.fakes import FakeLLM, HOOK, short_script
from tests.test_pipeline import settings
from ytgen import config, daily, gemini, pipeline, products, share, shorts
from ytgen.gemini import GeminiMedia, MockMedia
from ytgen.jobs import list_jobs
from ytgen.publish import meta
from ytgen.publish.mock import MockPublisher
from ytgen.publish.youtube import YouTubePublisher


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = settings(self.tmp.name)
        self.s.short_provider = "mock"
        self.s.products_file = Path(self.tmp.name) / "none.json"
        self.s.topics_file = Path(self.tmp.name) / "topics.txt"
        self.media, self.pub = MockMedia(self.s), MockPublisher(self.s)

    def daily(self, day="2026-12-30", **kw):
        return daily.run(self.s, today=day, **{"llm": FakeLLM(), "media": self.media, "publisher": self.pub, **kw})

    def clips(self):
        return [c for c in self.media.calls if c[0] == "clip"]


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class Daily(Base):
    def test_private_run_end_to_end(self):
        self.s.topics_file.write_text("# ideas\nburied boxes\n")
        job = self.daily()
        self.assertEqual(job.state, "published", job.error)
        self.assertEqual(job.idea, "buried boxes")
        self.assertTrue(shorts.checks_ok(job), job.render_checks)
        self.assertLessEqual(job.render["duration"], 28.5)
        self.assertEqual(len(self.clips()), 3)
        self.assertNotIn("0:00", self.pub.uploads[0]["description"])

    def test_same_day_makes_one_video_and_next_day_a_new_topic(self):
        self.s.topics_file.write_text("buried boxes\n")
        self.daily()
        self.daily()
        self.assertEqual((len(self.clips()), len(self.pub.uploads)), (3, 1))
        self.assertEqual(self.daily("2026-12-31").idea, "why caches go stale")

    def test_review_mode_never_uploads_and_stops_when_unwatched(self):
        self.s.daily_upload = "review"
        for d in range(1, 4):
            self.assertEqual(self.daily(f"2026-12-0{d}", topic=f"t{d}").state, "awaiting_final_approval")
        with self.assertRaises(RuntimeError):
            self.daily("2026-12-04", topic="t4")
        self.assertEqual(self.pub.uploads, [])

    def test_public_mode_holds_back_a_failed_check(self):
        self.s.daily_upload = "public"
        with mock.patch.object(shorts, "checks_ok", return_value=False):
            self.assertEqual(self.daily().state, "awaiting_final_approval")
        self.assertEqual(self.pub.uploads, [])

    def test_retry_buys_only_the_missing_clip(self):
        real, n = self.media.clip, []

        def flaky(*a):
            n.append(1)
            if len(n) == 3:
                raise RuntimeError("HTTP 503")
            real(*a)
        self.media.clip = flaky
        self.assertEqual(self.daily().state, "failed")
        self.assertEqual(self.daily().state, "published")
        self.assertEqual(len(n), 4)            # 2 good + 1 failed + 1 retried

    def test_cost_cap_and_overlong_voice_buy_nothing(self):
        self.s.short_max_cost = 0.5
        self.assertIn("no video was bought", self.daily().error)
        self.s.short_max_cost, self.s.short_seconds = 2.5, 18
        job = list_jobs(self.s.jobs_dir)[0]
        pipeline.retry(self.s, job)
        self.assertIn("no video was bought", pipeline.advance(self.s, job, media=self.media).error)
        self.assertEqual(self.clips(), [])

    def test_lock(self):
        (self.s.jobs_dir / ".daily.lock").touch()
        with self.assertRaises(daily.Busy):
            self.daily()


REPO_PRODUCTS = Path(__file__).parent.parent / "products.json"


class Rotation(Base):
    def test_every_product_gets_a_turn(self):
        items, jobs = products.load(REPO_PRODUCTS), []
        for d in range(1, 10):
            item = products.pick(items, jobs)
            jobs.append(pipeline.create(self.s, f"t{d}", short=True, daily=f"d{d}", product=item))
        names = [j.product["name"] for j in jobs]
        self.assertEqual(names[:8], [p["name"] for p in items])
        self.assertEqual(names[8], names[0])
        with self.assertRaises(ValueError):
            products.pick(items, jobs, "nope")

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_product_video(self):
        self.s.products_file = REPO_PRODUCTS
        job = self.daily(product="cardiq identity")
        self.assertEqual(job.state, "published", job.error)
        self.assertIn("https://cardiqidentity.com", self.pub.uploads[0]["description"])
        self.assertIn("Card I Q Identity", self.media.calls[2][1])
        captions = (job.folder(self.s.jobs_dir) / "captions.ass").read_text()
        self.assertIn("cardiqidentity.com", captions)
        self.assertNotIn("Card I Q", captions)

    def test_last_scene_must_name_the_product(self):
        r = shorts.check_script(short_script(), HOOK, self.s, {"name": "Unifyri"})
        self.assertIn("the last scene must name Unifyri", r["problems"])


class Sharing(Base):
    def setUp(self):
        super().setUp()
        self.job = pipeline.create(self.s, "x", short=True)
        self.job.package, self.job.seo = {"title": "T"}, {"description": "D #Shorts"}
        self.job.state, self.job.publish = "published", {"id": "v1"}
        self.job.save(self.s.jobs_dir)
        self.fb, self.ig = meta.MockShare("facebook"), meta.MockShare("instagram")

    def go(self):
        return share.run(self.s, self.pub, [self.fb, self.ig])

    def test_waits_for_public_then_posts_once(self):
        self.go()
        self.assertEqual(self.fb.posts, [])
        self.pub.now = {"v1": "public"}
        self.go()
        self.go()
        self.assertEqual((len(self.fb.posts), len(self.ig.posts)), (1, 1))
        self.assertIn("#Reels", self.fb.posts[0][1])

    def test_deleted_on_youtube_is_never_shared(self):
        self.pub.now = {"v1": "gone"}
        self.go()
        self.pub.now = {"v1": "public"}
        self.go()
        self.assertEqual(self.fb.posts, [])

    def test_failure_retries_three_times_and_uncertain_never(self):
        self.pub.now = {"v1": "public"}
        for error, calls in ((RuntimeError("no"), 3), (meta.Uncertain("timeout"), 1)):
            self.job.publish = {"id": "v1"}
            self.job.save(self.s.jobs_dir)
            with mock.patch.object(self.fb, "share", side_effect=error) as m:
                for _ in range(5):
                    self.go()
            self.assertEqual(m.call_count, calls)

    def test_meta_requests(self):
        self.s.meta_page_token, self.s.facebook_page_id, self.s.instagram_user_id = "tok", "p", "i"
        video = Path(self.tmp.name) / "v.mp4"
        video.write_bytes(b"12345")
        with mock.patch.object(meta.http, "request", return_value=(200, {}, b"{}")) as up:
            with mock.patch.object(meta.http, "post_json", return_value={"video_id": "9", "upload_url": "u"}) as post:
                meta.Facebook(self.s).share(video, "c")
                self.assertEqual(post.call_args[0][1]["video_state"], "PUBLISHED")
            with mock.patch.object(meta.http, "post_json", return_value={"id": "7", "uri": "u"}) as post, \
                    mock.patch.object(meta.http, "get_json", side_effect=[
                        {"status_code": "IN_PROGRESS"}, {"status_code": "FINISHED"}, {"permalink": "link"}]):
                self.assertEqual(meta.Instagram(self.s, poll_seconds=0).share(video, "c")["url"], "link")
                self.assertTrue(post.call_args_list[0][0][1]["is_ai_generated"])
            self.assertEqual(up.call_args[0][2]["file_size"], "5")
        with mock.patch.object(meta.http, "post_json", side_effect=TimeoutError()):
            with self.assertRaises(meta.Uncertain):
                meta.Facebook(self.s)._publish("x", {})


class Script(Base):
    def test_checks(self):
        self.assertTrue(shorts.check_script(short_script(), HOOK, self.s)["ok"])
        bad = short_script()
        bad["sections"][2]["text"] += " Subscribe for more."
        bad["sections"][1]["visual"] = ""
        self.assertEqual(len(shorts.check_script(bad, HOOK, self.s)["problems"]), 2)


class Gemini(Base):
    def reply(self, kind, **item):
        return {"status": "completed", "steps": [{"type": "model_output", "content": [{"type": kind, **item}]}]}

    def test_failed_download_is_not_paid_for_twice(self):
        self.s.gemini_api_key = "k"
        g, dest = GeminiMedia(self.s), Path(self.tmp.name) / "c.mp4"
        uri = f"{gemini.API}/files/abc-1:download?alt=media"
        with mock.patch.object(gemini.http, "post_json", return_value=self.reply("video", uri=uri)) as post, \
                mock.patch.object(gemini.http, "get_json", return_value={"state": "ACTIVE"}), \
                mock.patch.object(gemini.http, "request", side_effect=[OSError("reset"), (200, {}, b"mp4")]):
            with self.assertRaises(RuntimeError):
                g.clip("a shot", 9, dest)
            g.clip("a shot", 9, dest)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args[0][1]["response_format"]["duration"], "9s")
        self.assertEqual(dest.read_bytes(), b"mp4")

    def test_voice_and_refusal(self):
        self.s.gemini_api_key = "k"
        g, dest = GeminiMedia(self.s), Path(self.tmp.name) / "v.wav"
        with mock.patch.object(gemini.http, "post_json",
                               return_value=self.reply("audio", data=base64.b64encode(b"RIFF").decode())):
            g.speak("hi", dest)
        self.assertEqual(dest.read_bytes(), b"RIFF")
        with self.assertRaisesRegex(RuntimeError, "no video"):
            gemini.find_output({"status": "failed", "steps": []}, "video")


class Fixes(unittest.TestCase):
    def test_env_example_loads(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            config.load_dotenv(Path(__file__).parent.parent / ".env.example")
            s = config.Settings()
            self.assertEqual((s.language, s.words_per_minute, s.youtube_refresh_token, s.heygen_background),
                             ("en", 150, "", "#0b1424"))

    def test_metadata_youtube_would_reject(self):
        m = YouTubePublisher.metadata("List<T> in 1 minute", "a < b", ["x" * 60] * 15, "28", "private")["snippet"]
        self.assertNotIn("<", m["title"] + m["description"])
        self.assertLessEqual(sum(len(t) + 3 for t in m["tags"]), 500)


if __name__ == "__main__":
    unittest.main()
