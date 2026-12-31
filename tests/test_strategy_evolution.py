import unittest

from strategy_evolution import accepts, evolve_strategy


def rows(n=60):
    result = []
    for i in range(n):
        result.append({
            "side": "LONG" if i % 2 == 0 else "SHORT",
            "setup_score": 70 + (i % 15),
            "net_rr": 1.2 + (i % 5) * 0.2,
            "relative_volume": 0.7 + (i % 6) * 0.2,
            "entry_quality": 55 + (i % 25),
            "structure_aligned": i % 3 != 0,
            "confirmed_trigger": i % 4 != 0,
            "net_r": 0.8 if i % 4 else -0.5,
        })
    return result


class StrategyEvolutionTests(unittest.TestCase):
    def test_accepts_uses_only_entry_features(self):
        genes = {
            "min_score": 60, "min_rr": 1.0, "min_relative_volume": 0.6,
            "min_entry_quality": 50, "require_structure_alignment": 1.0,
            "require_confirmed_trigger": 1.0,
        }
        row = rows(1)[0]
        self.assertEqual(accepts(genes, row), bool(row["structure_aligned"] and row["confirmed_trigger"]))

    def test_chronological_split_and_deterministic_evolution(self):
        first = evolve_strategy(rows(), generations=4, population_size=10, seed=7,
                                min_train_trades=5, min_eval_trades=2)
        second = evolve_strategy(rows(), generations=4, population_size=10, seed=7,
                                 min_train_trades=5, min_eval_trades=2)
        self.assertEqual(first, second)
        self.assertEqual(first["split_sizes"], {"train": 36, "validation": 12, "test": 12})
        self.assertIn("expectancy_r", first["test"])

    def test_rejects_too_small_dataset(self):
        with self.assertRaises(ValueError):
            evolve_strategy(rows(20))

    def test_test_partition_does_not_change_selected_genes(self):
        original = rows()
        changed_test = rows()
        for row in changed_test[48:]:
            row["net_r"] = -9.0
        a = evolve_strategy(original, generations=5, population_size=12, seed=9,
                            min_train_trades=5, min_eval_trades=2)
        b = evolve_strategy(changed_test, generations=5, population_size=12, seed=9,
                            min_train_trades=5, min_eval_trades=2)
        self.assertEqual(a["genes"], b["genes"])


if __name__ == "__main__":
    unittest.main()
