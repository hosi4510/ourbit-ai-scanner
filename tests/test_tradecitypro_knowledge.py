import unittest

from tradecitypro_knowledge import (
    ACTIVE_RULES,
    CURRICULUM,
    SHADOW_RULES,
    STRATEGY_SERIES,
    curriculum_summary,
)


class TradeCityProCurriculumTests(unittest.TestCase):
    def test_core_curriculum_inventory_totals_97_lessons(self):
        self.assertEqual(curriculum_summary()["expected_core_lessons"], 97)

    def test_strategy_series_has_nine_parts(self):
        self.assertEqual(len(STRATEGY_SERIES), 9)

    def test_unreviewed_course_titles_do_not_change_live_scoring(self):
        self.assertEqual(ACTIVE_RULES, ())
        self.assertEqual(SHADOW_RULES, ())

    def test_all_core_playlists_have_explicit_pending_status(self):
        self.assertEqual(len(CURRICULUM), 3)
        self.assertTrue(all(v["status"] == "inventory_pending" for v in CURRICULUM.values()))


if __name__ == "__main__":
    unittest.main()
