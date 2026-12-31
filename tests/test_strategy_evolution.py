import unittest

from strategy_evolution import accepts, evolve_strategy, record_to_row, walk_forward_evaluate


def rows(n=90):
    result = []
    for i in range(n):
        result.append({
            "side": "LONG" if i % 2 == 0 else "SHORT",
            "setup_score": 70 + (i % 15),
            "net_rr": 1.2 + (i % 5) * 0.2,
            "relative_volume": 0.7 + (i % 6) * 0.2,
            "aligned_timeframes": i % 4,
            "structure_aligned": i % 3 != 0,
            "confirmed_trigger": i % 4 != 0,
            "net_r": 0.8 if i % 4 else -0.5,
            "timestamp": 1_700_000_000 + i * 900,
        })
    return result


class StrategyEvolutionTests(unittest.TestCase):
    def test_accepts_uses_only_entry_features(self):
        genes = {"min_score": 60, "min_rr": 1.0, "min_relative_volume": 0.6,
                 "min_aligned_timeframes": 1, "require_structure_alignment": 1.0,
                 "require_confirmed_trigger": 1.0}
        row = rows(1)[0]
        self.assertEqual(accepts(genes, row), bool(row["structure_aligned"] and row["confirmed_trigger"]))

    def test_chronological_split_and_deterministic_evolution(self):
        first = evolve_strategy(rows(), generations=4, population_size=10, seed=7,
                                min_train_trades=5, min_eval_trades=2)
        second = evolve_strategy(rows(), generations=4, population_size=10, seed=7,
                                 min_train_trades=5, min_eval_trades=2)
        self.assertEqual(first, second)
        self.assertEqual(first["split_sizes"], {"train": 54, "validation": 18, "test": 18})

    def test_rejects_too_small_dataset(self):
        with self.assertRaises(ValueError):
            evolve_strategy(rows(20))

    def test_test_partition_does_not_change_selected_genes(self):
        original, changed = rows(), rows()
        for row in changed[72:]:
            row["net_r"] = -9.0
        a = evolve_strategy(original, generations=5, population_size=12, seed=9,
                            min_train_trades=5, min_eval_trades=2)
        b = evolve_strategy(changed, generations=5, population_size=12, seed=9,
                            min_train_trades=5, min_eval_trades=2)
        self.assertEqual(a["genes"], b["genes"])

    def test_performance_record_adapter_uses_nested_entry_features(self):
        record = {
            "side": "SHORT", "raw_quality_score": 77, "weighted_rr": 1.8,
            "estimated_r": -1.02, "candle_time": 1000,
            "research_features": {
                "price_structure": {"aligned": True,
                                    "breakout_states": {"15m": "break_retest"}},
                "trend": {"aligned_timeframes": 2},
                "volume_participation": {"relative_volume": 1.4},
                "entry_execution": {},
            },
        }
        row = record_to_row(record)
        self.assertEqual(row["side"], "SHORT")
        self.assertTrue(row["confirmed_trigger"])
        self.assertEqual(row["net_r"], -1.02)

    def test_walk_forward_uses_future_chunks_after_training_history(self):
        result = walk_forward_evaluate(rows(90), folds=3, generations=2,
                                       population_size=8, min_train_trades=5,
                                       min_eval_trades=2)
        self.assertEqual(result["fold_count"], 3)
        self.assertGreater(result["folds"][1]["history_records"],
                           result["folds"][0]["history_records"])


if __name__ == "__main__":
    unittest.main()
