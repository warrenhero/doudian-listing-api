import unittest

from core.flow import STEPS, next_step


def product(**kw):
    base = {"vision_done": False, "collected": False, "gaps": 0, "confirmed": False}
    base.update(kw)
    return base


class FlowTest(unittest.TestCase):
    def test_empty_products_starts_with_validate_folder(self):
        self.assertEqual(next_step([]), "validate_folder")

    def test_order_of_steps(self):
        self.assertEqual(STEPS, ("validate_folder", "run_vision", "mark_collected",
                                 "wait_confirm", "done"))
        cases = [
            (product(), "run_vision"),
            (product(vision_done=True), "mark_collected"),
            (product(vision_done=True, collected=True, gaps=1), "wait_confirm"),
            (product(vision_done=True, collected=True), "wait_confirm"),
            (product(vision_done=True, collected=True, confirmed=True), "done"),
        ]
        for state, expected in cases:
            self.assertEqual(next_step([state]), expected, state)

    def test_vision_not_applicable_skips_run_vision(self):
        self.assertEqual(next_step([product(vision_required=False)]), "mark_collected")
        self.assertEqual(next_step([product(vision_required=True)]), "run_vision")

    def test_first_unfinished_product_wins(self):
        done = product(vision_done=True, collected=True, confirmed=True)
        self.assertEqual(next_step([done, product()]), "run_vision")

    def test_gaps_still_go_to_confirm(self):
        """缺项不再单独成阶段：有缺项也直接等确认，缺项在确认视图里一并看到。"""
        p = product(vision_done=True, collected=True, gaps=2)
        self.assertEqual(next_step([p]), "wait_confirm")
        p["gaps"] = 0
        self.assertEqual(next_step([p]), "wait_confirm")
        p["confirmed"] = True
        self.assertEqual(next_step([p]), "done")

    def test_rerun_after_manual_fill_is_stable(self):
        p = product(vision_done=True, collected=True, gaps=0)
        self.assertEqual({next_step([dict(p)]) for _ in range(5)}, {"wait_confirm"})


if __name__ == "__main__":
    unittest.main()
