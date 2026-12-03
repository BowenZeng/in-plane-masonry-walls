"""Engine against the clean-room calculator (verification/compare_cleanroom.py).

The clean room (verification/cleanroom.py) was written from CSA S304-14 and S304:24 without seeing the
engine. On a grid of about 3,100 walls (both editions; unreinforced, fully and partially grouted) every
compared resistance must agree within 0.5 %, except where a documented exception X1-X6 (clause and
PDF page in compare_cleanroom.py) says which reading the engine follows; the engine must then match the
clean room recomputed under that reading.

verification/mutation_test.py sets IPW_SKIP_CROSSCHECK=1 for its fast first pass and runs this file
on its own afterwards for the mutants that survive the other tests.
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERIFICATION = os.path.join(ROOT, "verification")
if VERIFICATION not in sys.path:
    sys.path.insert(0, VERIFICATION)

import compare_cleanroom  # noqa: E402


@unittest.skipIf(os.environ.get("IPW_SKIP_CROSSCHECK") == "1", "fast mutation pass (IPW_SKIP_CROSSCHECK=1)")
class CleanRoomCrossCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tally = compare_cleanroom.run()

    def test_no_unexplained_difference(self) -> None:
        self.assertEqual(self.tally.failures[:20], [], f"{len(self.tally.failures)} unexplained differences")

    def test_grid_covers_a_few_thousand_walls(self) -> None:
        self.assertGreaterEqual(self.tally.cases, 3000)
        self.assertGreaterEqual(self.tally.comparisons, 25000)

    def test_every_documented_exception_is_exercised(self) -> None:
        for key in compare_cleanroom.EXCEPTION_IDS:
            with self.subTest(exception=key):
                self.assertGreater(self.tally.applied[key], 0)

    def test_exceptions_x1_to_x5_are_real_differences(self) -> None:
        # Each of these readings changes some value by more than 0.5 % against the clean room as
        # written; otherwise the exception would be dead text. X6 (beta1 per part) is within 0.5 %
        # on this grid (0.56 % at most on the audit grid) and is only required to be exercised.
        for key in ("X1", "X2", "X3", "X4", "X5"):
            with self.subTest(exception=key):
                self.assertGreater(self.tally.changed[key], 0)


if __name__ == "__main__":
    unittest.main()
