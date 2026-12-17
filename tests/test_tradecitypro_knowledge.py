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

    def test_all_nine_strategy_topics_are_mapped_to_scanner_capabilities(self):
        self.assertEqual(curriculum_summary()["mapped_strategy_topics"], 9)
        self.assertTrue(all(item["scanner_targets"] for item in STRATEGY_SERIES))

    def test_unreviewed_video_content_does_not_change_live_scoring(self):
        self.assertEqual(ACTIVE_RULES, ())
        self.assertEqual(SHADOW_RULES, ())

    def test_all_core_playlists_are_explicitly_unverified_at_lesson_level(self):
        self.assertEqual(len(CURRICULUM), 3)
        self.assertTrue(all(
            v["status"] == "titles_not_individually_verified"
            for v in CURRICULUM.values()
        ))


if __name__ == "__main__":
    unittest.main()
