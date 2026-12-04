import os
import tempfile
import unittest
from pathlib import Path

from ytgen import pipeline, writer
from ytgen.avatar.mock import MockAvatarProvider
from ytgen.config import Settings
from ytgen.publish.mock import MockPublisher
from tests.fakes import HOOK, WEAK_HOOK, FakeLLM, good_script


def settings(tmp):
    os.environ.pop("YTGEN_VOICE_FILE", None)
    s = Settings()
    s.jobs_dir = Path(tmp)
    s.voice_file = Path(tmp) / "voice.md"
    s.avatar_provider = s.publisher = "mock"
    return s


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = settings(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_run_stops_at_both_human_gates(self):
        job = pipeline.create(self.s, "yard planning number", minutes=1)
        llm, avatar, pub = FakeLLM(), MockAvatarProvider(self.s), MockPublisher(self.s)

        job = pipeline.advance(self.s, job, llm=llm)
        self.assertEqual(job.state, "awaiting_script_approval", job.error)
        self.assertEqual(job.hook["text"], HOOK)
        self.assertTrue((job.folder(self.s.jobs_dir) / "review.md").exists())
        # nothing rendered or published yet
        job = pipeline.advance(self.s, job, avatar=avatar, publisher=pub)
        self.assertEqual(job.state, "awaiting_script_approval")
        self.assertEqual(pub.uploads, [])

        pipeline.approve(self.s, job)
        job = pipeline.advance(self.s, job, avatar=avatar)
        self.assertEqual(job.state, "awaiting_final_approval", job.error)
        self.assertIn("deadair", job.render_checks)
        self.assertTrue(job.render_checks["chapters"]["ok"], job.render_checks["chapters"])
        self.assertEqual(pub.uploads, [])

        pipeline.approve(self.s, job, final=True)
        job = pipeline.advance(self.s, job, publisher=pub)
        self.assertEqual(job.state, "published")
        up = pub.uploads[0]
        self.assertEqual(up["title"], job.package["title"])
        self.assertIn("0:00 Why plans fail", up["description"])

    def test_weak_hook_is_rewritten(self):
        better = "You waste 40 minutes a shift on rehandles, but nobody checks the one number behind them. Why?"
        llm = FakeLLM(hooks=[WEAK_HOOK], rewrites=[[better]],
                      scripts=[good_script(hook=better)])
        job = pipeline.advance(self.s, pipeline.create(self.s, "x", minutes=1), llm=llm)
        self.assertEqual(job.state, "awaiting_script_approval", job.error)
        self.assertEqual(job.hook["text"], better)
        self.assertTrue(any(c[0] == "hook-rewrite-1" for c in llm.calls))

    def test_hook_below_floor_fails_before_script(self):
        llm = FakeLLM(hooks=[WEAK_HOOK], rewrites=[[WEAK_HOOK], [WEAK_HOOK]])
        job = pipeline.advance(self.s, pipeline.create(self.s, "x", minutes=1), llm=llm)
        self.assertEqual(job.state, "failed")
        self.assertFalse(any(c[0].startswith("script") for c in llm.calls))

    def test_script_too_long_is_sent_back_with_reasons(self):
        long = good_script(words_per_section=(120, 120, 120, 120))
        llm = FakeLLM(scripts=[long, good_script()])
        job = pipeline.advance(self.s, pipeline.create(self.s, "x", minutes=1), llm=llm)
        self.assertEqual(job.state, "awaiting_script_approval", job.error)
        self.assertEqual(len(job.script_checks), 2)
        second_prompt = [u for st, u in llm.calls if st == "script-2"][0]
        self.assertIn("spoken words", second_prompt)

    def test_failing_title_is_rewritten(self):
        bad = [{"title": "the yard", "thumbnail_text": "the yard"}]
        good = [{"title": "Yard Planning: The 1 Number That Saves 40 Minutes", "thumbnail_text": "NOBODY CHECKS"}]
        llm = FakeLLM(packages=[bad, good])
        job = pipeline.advance(self.s, pipeline.create(self.s, "x", minutes=1), llm=llm)
        self.assertEqual(job.state, "awaiting_script_approval", job.error)
        self.assertEqual(job.package["thumbnail_text"], "NOBODY CHECKS")

    def test_reject_feeds_note_back(self):
        llm = FakeLLM()
        job = pipeline.advance(self.s, pipeline.create(self.s, "x", minutes=1), llm=llm)
        pipeline.reject(self.s, job, "talk about cost, not speed")
        job = pipeline.advance(self.s, job, llm=llm)
        self.assertEqual(job.state, "awaiting_script_approval")
        self.assertIn("talk about cost", [u for st, u in llm.calls if st == "hooks"][-1])

    def test_approve_out_of_order_refused(self):
        job = pipeline.create(self.s, "x", minutes=1)
        with self.assertRaises(pipeline.NotReady):
            pipeline.approve(self.s, job, final=True)


class Writer(unittest.TestCase):
    def test_beats_not_spoken(self):
        self.assertEqual(writer.spoken("Hello [BEAT: zoom in] world."), "Hello world.")

    def test_subscribe_in_opening_flagged(self):
        s = Settings()
        sc = good_script()
        sc["sections"][0]["text"] = HOOK + " Subscribe now. " + sc["sections"][0]["text"][len(HOOK):]
        r = writer.check_script(sc, HOOK, 1, s)
        self.assertTrue(any("subscribe" in p for p in r["problems"]))


class HeyGenScenes(unittest.TestCase):
    def test_long_section_split_at_sentences(self):
        from ytgen.avatar.heygen import split_scenes
        text = " ".join(["This is one sentence of the script."] * 300)
        scenes = split_scenes([text, "Short."], limit=1000)
        self.assertTrue(all(len(x) <= 1000 for x in scenes))
        self.assertEqual(scenes[-1], "Short.")
        self.assertEqual(" ".join(scenes[:-1]), text)


class YouTubeMeta(unittest.TestCase):
    def test_synthetic_disclosed_and_schedule_forces_private(self):
        from ytgen.publish.youtube import YouTubePublisher
        m = YouTubePublisher.metadata("t", "d", ["a"], "28", "public", "2026-12-10T15:00:00Z")
        self.assertTrue(m["status"]["containsSyntheticMedia"])
        self.assertEqual(m["status"]["privacyStatus"], "private")


if __name__ == "__main__":
    unittest.main()
