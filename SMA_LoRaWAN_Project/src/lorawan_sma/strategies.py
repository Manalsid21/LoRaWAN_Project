
"""Strategies for the LoRaWAN congestion-game simulator."""

from abc import ABC, abstractmethod
from pathlib import Path
import hashlib
import itertools
import json
import time

import numpy as np

from scipy.optimize import milp, Bounds, LinearConstraint


class Strategy(ABC):
    @abstractmethod
    def run(self, runtime):
        pass


class SelfishUncoordinated(Strategy):
    """One-shot independent decisions without coordination."""

    def run(self, rt):
        game = rt.game
        n = len(game.weights)

        allocation = [-1] * n
        counts = np.zeros(len(game.resources), dtype=int)

        for i in rt.rng.permutation(n):
            empty_counts = np.zeros(
                len(game.resources),
                dtype=int,
            )

            candidates = [
                resource
                for resource in range(len(game.resources))
                if game.feasible(i, resource, empty_counts)
            ]

            best_utility = max(
                (
                    game.utility(i, resource, 1)
                    for resource in candidates
                ),
                default=0.0,
            )

            ties = [
                resource
                for resource in candidates
                if abs(
                    game.utility(i, resource, 1) - best_utility
                ) < 1e-9
            ]

            resource = (
                int(rt.rng.choice(ties))
                if ties and best_utility > 0
                else -1
            )

            # Admission is capacity-aware, but decisions remain
            # independent of the congestion created by other devices.
            if resource >= 0 and counts[resource] >= game.capacity[resource]:
                resource = -1

            if resource >= 0:
                counts[resource] += 1

            allocation[i] = resource

        rt.apply(allocation)

        return {
            "rounds": 0,
            "converged": False,
            "equilibrium_verified": game.verify_equilibrium(allocation),
            "moves": 0,
            "history": [game.metrics(allocation)],
            "consensus_iterations": 0,
            "consensus_final_disagreement": None,
        }


class ConsensusAlgorithm:
    """Distributed average-consensus estimation over active gateways."""

    def __init__(self, tolerance):
        if tolerance <= 0:
            raise ValueError("Consensus tolerance must be positive")

        self.tolerance = float(tolerance)
        self.total_iterations = 0
        self.last_error = None

    def estimate(self, rt, epoch):
        members = list(rt.active_gateways)

        if not members:
            raise RuntimeError(
                "Consensus cannot run without active gateways"
            )

        if len(set(members)) != len(members):
            raise RuntimeError(
                "Duplicate gateway IDs in consensus membership"
            )

        n_gateways = len(members)
        allocation = rt.server.allocation

        # Each gateway starts with its local allocation counts.
        for position, gateway in enumerate(members):
            local_allocations = [
                resource
                for i, resource in enumerate(allocation)
                if i % n_gateways == position
            ]

            rt.bus.request(
                f"gateway/{gateway}/init",
                {
                    "members": members,
                    "local_allocations": local_allocations,
                    "epoch": epoch,
                },
            )

        # The gateways exchange their estimates through MQTT.
        # The stopping criterion is based on the maximum
        # pairwise disagreement between estimated vectors.
        for iteration in range(1, 36):
            estimates = []

            for gateway in members:
                reply = rt.bus.request(
                    f"gateway/{gateway}/mix",
                    {
                        "epoch": epoch,
                        "iteration": iteration,
                    },
                )

                value = reply["value"]

                if value.get("missing"):
                    raise RuntimeError(
                        "Missing previous consensus estimate "
                        f"at gateway {gateway}, iteration {iteration}"
                    )

                estimate = np.asarray(
                    value["estimate"],
                    dtype=float,
                )

                if estimate.shape != (
                    len(rt.game.resources),
                ):
                    raise RuntimeError(
                        "Invalid consensus estimate dimensions"
                    )

                estimates.append(estimate * n_gateways)

            error = max(
                float(
                    np.max(
                        np.abs(estimates[i] - estimates[j])
                    )
                )
                for i in range(n_gateways)
                for j in range(n_gateways)
            )

            self.total_iterations += 1

            if error < self.tolerance:
                self.last_error = error

                estimated_counts = np.rint(
                    estimates[0]
                ).astype(int)

                if np.any(estimated_counts < 0):
                    raise RuntimeError(
                        "Consensus produced negative resource counts"
                    )

                if int(estimated_counts.sum()) != sum(
                    resource >= 0 for resource in allocation
                ):
                    raise RuntimeError(
                        "Consensus count total does not match "
                        "the number of allocated devices"
                    )

                return estimated_counts, iteration, error

        raise RuntimeError(
            "Consensus was not certified within 35 iterations"
        )


class NashStrategy(Strategy):
    """Best-response adaptation until a pure Nash equilibrium."""

    def run(self, rt):
        return rt.adapt(consensus=False)


class DistributedConsensusStrategy(Strategy):
    """Best-response adaptation using distributed gateway estimates."""

    def run(self, rt):
        return rt.adapt(consensus=True)


class CentralizedOptimum(Strategy):
    """
    Exact aggregated MILP optimizer.

    The formulation assumes:
    - Homogeneous minimum spreading factor.
    - Two utility classes with weights 1 and 5.
    - Identical channel characteristics.
    """

    def __init__(self, cache_dir):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(
            exist_ok=True,
            parents=True,
        )

    @staticmethod
    def _validate_game(game):
        if len(set(game.min_sfs.tolist())) != 1:
            raise ValueError(
                "Exact aggregated optimizer requires homogeneous coverage"
            )

        weights = sorted(set(game.weights.tolist()))

        if weights != [1.0, 5.0]:
            raise ValueError(
                "Exact aggregated optimizer expects "
                "telemetry=1 and alarm=5"
            )

        if len(game.resources) == 0:
            raise ValueError("No resources available")

    @staticmethod
    def _cache_key(game):
        """Build a cache key from every parameter affecting the optimum."""

        config = game.config

        parameters = {
            "n": len(game.weights),
            "alarm_count": int((game.weights == 5).sum()),
            "telemetry_count": int((game.weights == 1).sum()),
            "weights": game.weights.tolist(),
            "minimum_sf": game.min_sfs.tolist(),
            "resources": game.resources,
            "capacity": game.capacity.tolist(),
            "airtime": game.toa.tolist(),
            "energy": game.energy.tolist(),
            "q": game.q,
            "channels": config.channels,
            "sf_min": config.sf_min,
            "sf_max": config.sf_max,
            "period_s": config.period_s,
            "payload_bytes": config.phy_payload_bytes,
            "bandwidth_hz": config.bandwidth_hz,
            "tx_power_w": config.tx_power_w,
            "energy_coefficient": config.energy_coefficient,
            "duty_cycle": config.duty_cycle,
            "max_load": config.max_load,
            "packet_budget": config.packet_budget,
            "gateways": config.gateways,
            "gateway_reception": config.gateway_reception,
        }

        serialized = json.dumps(
            parameters,
            sort_keys=True,
            separators=(",", ":"),
        )

        return hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()

    def solve(self, game):
        self._validate_game(game)

        key = self._cache_key(game)
        cache_path = self.cache_dir / f"{key}.json"

        if cache_path.exists():
            cached = json.loads(
                cache_path.read_text(encoding="utf-8")
            )

            if cached.get("cache_key") == key:
                return cached

        alarm_count = int(
            (game.weights == 5).sum()
        )

        telemetry_count = (
            len(game.weights) - alarm_count
        )

        # FIX: Exclude spreading factors below the common
        # minimum coverage requirement.
        minimum_sf = int(game.min_sfs[0])

        spreading_factors = sorted(
            set(
                sf
                for _, sf in game.resources
                if sf >= minimum_sf
            )
        )

        if not spreading_factors:
            raise RuntimeError(
                "No spreading factor satisfies the minimum coverage requirement"
            )

        # A configuration represents a channel assigned to
        # a given spreading factor, with k alarm devices
        # and t telemetry devices.
        configurations = []
        objective = []

        for sf_index, sf in enumerate(spreading_factors):
            resource = game.resources.index((0, sf))
            capacity = int(game.capacity[resource])

            for total in range(
                min(capacity, alarm_count + telemetry_count) + 1
            ):
                min_alarm = max(
                    0,
                    total - telemetry_count,
                )

                max_alarm = min(
                    total,
                    alarm_count,
                )

                for alarms in range(
                    min_alarm,
                    max_alarm + 1,
                ):
                    telemetry = total - alarms

                    configurations.append(
                        (sf_index, alarms, telemetry)
                    )

                    social_benefit = (
                        5 * alarms + telemetry
                    ) * game.pdr(resource, total)

                    energy_cost = (
                        total
                        * game.config.energy_coefficient
                        * game.energy[resource]
                    )

                    objective.append(
                        -(social_benefit - energy_cost)
                    )

        if not configurations:
            raise RuntimeError(
                "No configurations available for optimization"
            )

        # Constraints:
        # 1. Exactly 'channels' configurations per SF.
        # 2. All alarm devices must be accounted for.
        # 3. All telemetry devices must be accounted for.
        matrix = np.zeros(
            (
                len(spreading_factors) + 2,
                len(configurations),
            ),
            dtype=float,
        )

        for j, (sf_index, alarms, telemetry) in enumerate(
            configurations
        ):
            matrix[sf_index, j] = 1
            matrix[-2, j] = alarms
            matrix[-1, j] = telemetry

        lower = np.concatenate(
            [
                np.full(
                    len(spreading_factors),
                    game.config.channels,
                ),
                [alarm_count, telemetry_count],
            ]
        )

        upper = lower.copy()

        start = time.perf_counter()

        solution = milp(
            c=np.asarray(objective, dtype=float),
            integrality=np.ones(
                len(configurations),
                dtype=int,
            ),
            bounds=Bounds(
                np.zeros(len(configurations)),
                np.full(
                    len(configurations),
                    game.config.channels,
                ),
            ),
            constraints=LinearConstraint(
                matrix,
                lower,
                upper,
            ),
            options={
                "time_limit": 120,
                "mip_rel_gap": 1e-9,
            },
        )

        elapsed = time.perf_counter() - start

        if not solution.success:
            raise RuntimeError(
                "Central optimum was not certified: "
                + str(solution.message)
            )

        if solution.x is None or solution.fun is None:
            raise RuntimeError(
                "MILP solver did not return a valid solution"
            )

        gap = getattr(solution, "mip_gap", None)

        if gap is not None and gap > 1e-8:
            raise RuntimeError(
                f"Central optimum gap is too large: {gap}"
            )

        if not np.allclose(
            solution.x,
            np.rint(solution.x),
            atol=1e-7,
        ):
            raise RuntimeError(
                "MILP solution contains non-integer configuration counts"
            )

        chosen = []

        for j, value in enumerate(solution.x):
            count = int(round(value))

            if count < 0 or count > game.config.channels:
                raise RuntimeError(
                    "MILP returned an invalid channel count"
                )

            for _ in range(count):
                chosen.append(
                    list(configurations[j])
                )

        if len(chosen) != (
            len(spreading_factors) * game.config.channels
        ):
            raise RuntimeError(
                "MILP configuration count does not match "
                "the available channels"
            )

        result = {
            "cache_key": key,
            "optimal_utility": float(-solution.fun),
            "optimality_gap": (
                float(gap) if gap is not None else None
            ),
            "solver_status": str(solution.message),
            "solve_seconds": elapsed,
            "configurations": chosen,
            "sfs": spreading_factors,
            "variables": len(configurations),
        }

        temporary_path = cache_path.with_suffix(".tmp")

        temporary_path.write_text(
            json.dumps(result, indent=2),
            encoding="utf-8",
        )

        temporary_path.replace(cache_path)

        return result

    def run(self, rt):
        game = rt.game
        data = self.solve(game)

        critical_devices = list(
            np.flatnonzero(game.weights == 5)
        )

        telemetry_devices = list(
            np.flatnonzero(game.weights == 1)
        )

        allocation = [-1] * len(game.weights)

        channel_for_sf = {
            sf: 0
            for sf in data["sfs"]
        }

        for sf_index, alarms, telemetry in data["configurations"]:
            sf = data["sfs"][sf_index]
            channel = channel_for_sf[sf]

            if channel >= game.config.channels:
                raise RuntimeError(
                    "Optimizer assigned too many configurations "
                    "to one spreading factor"
                )

            channel_for_sf[sf] += 1

            resource = game.resources.index(
                (channel, sf)
            )

            for _ in range(alarms):
                if not critical_devices:
                    raise RuntimeError(
                        "Optimizer assigned too many alarm devices"
                    )

                allocation[critical_devices.pop()] = resource

            for _ in range(telemetry):
                if not telemetry_devices:
                    raise RuntimeError(
                        "Optimizer assigned too many telemetry devices"
                    )

                allocation[telemetry_devices.pop()] = resource

        if critical_devices or telemetry_devices:
            raise RuntimeError(
                "Optimizer did not allocate all application devices"
            )

        counts = game.counts(allocation)

        if np.any(counts > game.capacity):
            raise RuntimeError(
                "Central optimizer produced a capacity violation"
            )

        rt.apply(allocation)

        actual_utility = game.metrics(
            allocation
        )["utility_total"]

        if not np.isclose(
            actual_utility,
            data["optimal_utility"],
            atol=1e-5,
        ):
            raise RuntimeError(
                "Central optimum utility does not match "
                "the applied allocation: "
                f"expected={data['optimal_utility']}, "
                f"actual={actual_utility}"
            )

        return {
            "rounds": 1,
            "converged": True,
            "equilibrium_verified": game.verify_equilibrium(
                allocation
            ),
            "moves": int(
                sum(resource >= 0 for resource in allocation)
            ),
            "history": [game.metrics(allocation)],
            "consensus_iterations": 0,
            "consensus_final_disagreement": None,
            "optimizer": data,
        }


def enumerate_small_game(game):
    """
    Enumerate a reduced game to calculate the exact worst-equilibrium
    Price of Anarchy.

    This function is intended only for small instances.
    """

    n = len(game.weights)
    resource_count = len(game.resources)

    profile_count = (resource_count + 1) ** n

    best_social_utility = -float("inf")
    worst_equilibrium_utility = float("inf")

    equilibria = 0
    feasible_profiles = 0

    for profile in itertools.product(
        range(-1, resource_count),
        repeat=n,
    ):
        counts = game.counts(profile)

        if np.any(counts > game.capacity):
            continue

        if any(
            resource >= 0
            and game.resources[resource][1] < game.min_sfs[i]
            for i, resource in enumerate(profile)
        ):
            continue

        feasible_profiles += 1

        social_utility = game.metrics(
            profile
        )["utility_total"]

        best_social_utility = max(
            best_social_utility,
            social_utility,
        )

        if game.verify_equilibrium(profile):
            equilibria += 1

            worst_equilibrium_utility = min(
                worst_equilibrium_utility,
                social_utility,
            )

    if equilibria == 0:
        worst_equilibrium_utility = None
        price_of_anarchy = None

    elif worst_equilibrium_utility <= 0:
        price_of_anarchy = None

    else:
        price_of_anarchy = (
            best_social_utility / worst_equilibrium_utility
        )

    return {
        "agents": n,
        "resources": resource_count,
        "profiles_enumerated": profile_count,
        "feasible_profiles": feasible_profiles,
        "equilibria": equilibria,
        "social_optimum": (
            best_social_utility
            if feasible_profiles > 0
            else None
        ),
        "worst_equilibrium_utility": worst_equilibrium_utility,
        "poa": price_of_anarchy,
        "scope": (
            "Exact worst feasible pure equilibrium, "
            "reduced instance only"
        ),
    }
