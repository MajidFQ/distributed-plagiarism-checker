import json
from pathlib import Path
import unittest

from checker import compare, compare_pairs, fingerprints, score
from student_kit.corpus import make_reports
from student_kit.selfcheck import same_top

CARD = json.loads(Path(__file__).with_name("FA23-BCS-045.json").read_text())


class CheckerTests(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(fingerprints("The A1, of b! C and d"), {("a1", "c"), ("b", "d")})
        self.assertEqual(fingerprints("x x x x"), {("x", "x")})
        self.assertEqual(score(set(), set()), 0)
        self.assertEqual(compare([{1}, {1, 2, 3, 4}], 0, 2),
                         {"compared": 1, "flagged": 1, "top": [[0, 1, 250]]})
        self.assertEqual(compare([set()] * 5, 0, 4)["top"],
                         [[0, 1, 0], [0, 2, 0], [0, 3, 0], [0, 4, 0], [1, 2, 0]])

    def test_ranges(self):
        prints = [{i} for i in range(10)]
        pairs = [[i, j, 0] for i in range(10) for j in range(i+1, 10)]
        for k, pair in enumerate(pairs):
            self.assertEqual(compare_pairs(prints, k, k+1)["top"], [pair])
        self.assertEqual(compare(prints, 7, 9)["top"], pairs[-3:])
        self.assertEqual(compare([], 0, 0)["compared"], 0)

    def test_walkthrough(self):
        step = CARD["step_by_step"]
        reports = make_reports(step["seed"], step["reports"])
        a, b = (fingerprints(reports[i]) for i in step["pair"])
        self.assertEqual((len(a), len(b), len(a & b), score(a, b)), (135, 135, 102, 755))

    def test_card(self):
        for example in CARD["examples"]:
            n = example["reports"]
            with self.subTest(reports=n):
                prints = list(map(fingerprints, make_reports(example["seed"], n)))
                got = compare(prints, 0, n)
                want = example["result"]
                self.assertEqual(got["compared"], n * (n-1) // 2)
                self.assertEqual(got["flagged"], want["flagged"])
                self.assertTrue(same_top(got["top"], want["top"]), got)


if __name__ == "__main__":
    unittest.main()
