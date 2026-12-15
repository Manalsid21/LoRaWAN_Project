
import itertools
import unittest
import tempfile

from dataclasses import replace
from pathlib import Path

import numpy as np

from lorawan_sma.radio import Config, Game, airtime
from lorawan_sma.knowledge import KnowledgeBase
from lorawan_sma.strategies import (
    CentralizedOptimum,
    enumerate_small_game,
)


class ModelTests(unittest.TestCase):

    def test_airtime_reference_values(self):
        self.assertAlmostEqual(
            airtime(7, 20),
            0.056576,
            places=6,
        )

        self.assertAlmostEqual(
            airtime(12, 20),
            1.318912,
            places=6,
        )

        self.assertTrue(
            all(
                airtime(s + 1) > airtime(s)
                for s in range(7, 12)
            )
        )

    def test_duty_and_coverage_constraints(self):
        game = Game(
            replace(Config(), period_s=10),
            [1],
            [12],
        )

        self.assertFalse(
            any(
                game.feasible(
                    0,
                    r,
                    np.zeros(len(game.resources), dtype=int),
                )
                for r in range(len(game.resources))
            )
        )

        self.assertEqual(
            game.best_response(
                0,
                -1,
                np.zeros(len(game.resources), dtype=int),
            ),
            (-1, 0.0),
        )

    def test_capacity(self):
        game = Game(
            replace(
                Config(),
                channels=1,
                sf_max=7,
                packet_budget=1,
            ),
            [1, 1],
            [7, 7],
        )

        self.assertFalse(
            game.feasible(
                1,
                0,
                np.array([1]),
            )
        )

    def test_weighted_potential_identity(self):
        game = Game(
            replace(
                Config(),
                channels=2,
                sf_max=8,
            ),
            [5, 1, 1],
            [7, 7, 7],
        )

        allocation = [0, 0, 1]

        for i in range(3):
            for resource in range(-1, 4):
                new_allocation = allocation.copy()
                new_allocation[i] = resource

                old_counts = game.counts(allocation)
                new_counts = game.counts(new_allocation)

                delta = (
                    game.utility(
                        i,
                        resource,
                        int(new_counts[resource])
                        if resource >= 0 else 0,
                    )
                    -
                    game.utility(
                        i,
                        allocation[i],
                        int(old_counts[allocation[i]])
                        if allocation[i] >= 0 else 0,
                    )
                )

                self.assertAlmostEqual(
                    delta,
                    game.weights[i] * (
                        game.potential(new_allocation)
                        - game.potential(allocation)
                    ),
                    places=10,
                )

    def test_exact_optimum_matches_enumeration(self):
        game = Game(
            replace(
                Config(),
                channels=2,
                sf_max=8,
                packet_budget=2,
            ),
            [5, 1, 1, 1],
            [7] * 4,
        )

        exact = enumerate_small_game(game)

        with tempfile.TemporaryDirectory() as directory:
            result = CentralizedOptimum(directory).solve(game)

        self.assertAlmostEqual(
            exact["social_optimum"],
            result["optimal_utility"],
            places=8,
        )

        self.assertEqual(
            result["optimality_gap"],
            0.0,
        )

    def test_centralized_optimizer_respects_minimum_sf(self):
        game = Game(
            replace(
                Config(),
                channels=1,
                sf_min=7,
                sf_max=8,
            ),
            [5, 1],
            [8, 8],
        )

        with tempfile.TemporaryDirectory() as directory:
            result = CentralizedOptimum(directory).solve(game)

        self.assertEqual(
            result["sfs"],
            [8],
        )

        self.assertTrue(
            all(
                sf >= 8
                for sf in result["sfs"]
            )
        )

        for sf_index, alarms, telemetry in result["configurations"]:
            self.assertGreaterEqual(
                result["sfs"][sf_index],
                8,
            )

    def test_ontology_queries(self):
        kb = KnowledgeBase(
            Path(__file__).resolve().parents[1]
            / "knowledge"
            / "lorawan.owl"
        )

        self.assertEqual(
            kb.query("alarm")["weight"],
            5,
        )

        self.assertEqual(
            kb.query("telemetry")["weight"],
            1,
        )

        self.assertEqual(
            kb.query("alarm")["duty_cycle"],
            0.01,
        )

        self.assertEqual(
            kb.query("alarm", 11)["minimum_sf"],
            11,
        )

    def test_jain_nonnegative_shares(self):
        game = Game(
            replace(
                Config(),
                channels=2,
                sf_max=7,
            ),
            [5, 1],
            [7, 7],
        )

        self.assertAlmostEqual(
            game.metrics([0, 1])["jain_pdr"],
            1,
        )

        self.assertAlmostEqual(
            game.metrics([0, -1])["jain_pdr"],
            0.5,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
