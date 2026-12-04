import unittest

from ytgen import gates


class HookGate(unittest.TestCase):
    def test_strong_hook_passes_and_weak_fails(self):
        from tests.fakes import HOOK, WEAK_HOOK
        self.assertTrue(gates.hook_gate(HOOK, 55)["ok"])
        weak = gates.hook_gate(WEAK_HOOK, 55)
        self.assertFalse(weak["ok"])
        self.assertIn(weak["weakest"], gates.hookscore.FIX)

    def test_formulas_loaded(self):
        self.assertGreaterEqual(len(gates.HOOK_FORMULAS), 10)


class TitleGate(unittest.TestCase):
    def test_duplicate_words_block(self):
        r = gates.title_gate("Yard Planning in 5 Steps", "YARD PLANNING", 70)
        self.assertIn("duplicate", r["blocking"])
        self.assertFalse(r["ok"])

    def test_good_title(self):
        r = gates.title_gate("Yard Planning: 5 Mistakes That Cost Hours", "NOBODY CHECKS", 70)
        self.assertTrue(r["ok"], r)


class Chapters(unittest.TestCase):
    def test_rules(self):
        ok = [{"start": 0, "title": "a"}, {"start": 30, "title": "b"}, {"start": 60, "title": "c"}]
        self.assertTrue(gates.chapters_gate(ok, 90)["ok"])
        self.assertFalse(gates.chapters_gate(ok[:2], 90)["ok"])
        self.assertFalse(gates.chapters_gate([{"start": 5, "title": "a"}] + ok[1:], 90)["ok"])
        self.assertFalse(gates.chapters_gate(ok, 65)["ok"])  # last one is 5s

    def test_merge_short(self):
        ch = [{"start": 0, "title": "a"}, {"start": 30, "title": "b"}, {"start": 34, "title": "c"},
              {"start": 60, "title": "d"}]
        merged = gates.merge_short_chapters(ch, 120)
        self.assertEqual([c["title"] for c in merged], ["a", "c", "d"])
        self.assertTrue(gates.chapters_gate(merged, 120)["ok"])


class DeadAir(unittest.TestCase):
    def test_long_gap_found(self):
        srt = "".join(f"{i}\n00:00:{s:02d},000 --> 00:00:{s + 2:02d},000\nline number {i} here\n\n"
                      for i, s in enumerate([0, 3, 6, 12, 15, 18, 21], 1))
        r = gates.deadair_gate(gates.write_temp_srt(srt), 1.5)
        self.assertFalse(r["ok"])
        self.assertEqual(len(r["long_gaps"]), 1)


if __name__ == "__main__":
    unittest.main()
