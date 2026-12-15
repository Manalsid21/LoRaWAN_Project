
"""Analytical LoRaWAN congestion-game model.

This is an educational analytical model, not a calibrated LoRa PHY
simulator and not a measurement of real radio transmissions.
"""

from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class Config:
    channels: int = 3
    sf_min: int = 7
    sf_max: int = 12
    period_s: float = 240.0
    phy_payload_bytes: int = 33
    bandwidth_hz: int = 125000
    tx_power_w: float = 0.1
    energy_coefficient: float = 0.25
    duty_cycle: float = 0.01
    max_load: float = 0.35
    packet_budget: int = 32
    gateways: int = 3
    gateway_reception: float = 0.85
    control_budget: int = 16
    max_rounds: int = 160
    consensus_tol: float = 0.04

    def __post_init__(self):
        if self.channels < 1:
            raise ValueError("channels must be at least 1")

        if not (7 <= self.sf_min <= self.sf_max <= 12):
            raise ValueError("Spreading factors must satisfy 7 <= sf_min <= sf_max <= 12")

        if self.period_s <= 0:
            raise ValueError("period_s must be positive")

        if self.phy_payload_bytes < 1:
            raise ValueError("phy_payload_bytes must be positive")

        if self.bandwidth_hz <= 0:
            raise ValueError("bandwidth_hz must be positive")

        if self.tx_power_w < 0:
            raise ValueError("tx_power_w cannot be negative")

        if self.energy_coefficient < 0:
            raise ValueError("energy_coefficient cannot be negative")

        if not (0 < self.duty_cycle <= 1):
            raise ValueError("duty_cycle must be in (0, 1]")

        if not (0 < self.max_load <= 1):
            raise ValueError("max_load must be in (0, 1]")

        if self.packet_budget < 1:
            raise ValueError("packet_budget must be at least 1")

        if self.gateways < 1:
            raise ValueError("gateways must be at least 1")

        if not (0 <= self.gateway_reception <= 1):
            raise ValueError("gateway_reception must be in [0, 1]")

        if self.control_budget < 1:
            raise ValueError("control_budget must be at least 1")

        if self.max_rounds < 1:
            raise ValueError("max_rounds must be at least 1")

        if self.consensus_tol <= 0:
            raise ValueError("consensus_tol must be positive")


def airtime(
    sf,
    payload=33,
    bw=125000,
    coding_rate=1,
    preamble=8,
    crc=1,
    implicit=0,
):
    """Calculate approximate LoRa packet airtime in seconds."""

    if not isinstance(sf, (int, np.integer)) or not 7 <= sf <= 12:
        raise ValueError("sf must be an integer between 7 and 12")

    if payload < 1:
        raise ValueError("payload must be positive")

    if bw <= 0:
        raise ValueError("bandwidth must be positive")

    if coding_rate not in range(1, 5):
        raise ValueError("coding_rate must be between 1 and 4")

    if preamble < 0:
        raise ValueError("preamble cannot be negative")

    if crc not in (0, 1) or implicit not in (0, 1):
        raise ValueError("crc and implicit must be 0 or 1")

    symbol_duration = (2 ** sf) / bw

    low_data_rate_optimization = int(symbol_duration > 0.016)

    numerator = (
        8 * payload
        - 4 * sf
        + 28
        + 16 * crc
        - 20 * implicit
    )

    denominator = 4 * (
        sf - 2 * low_data_rate_optimization
    )

    payload_symbols = (
        8
        + max(
            math.ceil(numerator / denominator)
            * (coding_rate + 4),
            0,
        )
    )

    return (
        preamble + 4.25 + payload_symbols
    ) * symbol_duration


class Game:
    """Shared feasibility constraints and weighted congestion utilities."""

    def __init__(self, config=Config(), weights=None, min_sfs=None):
        self.config = config

        self.resources = [
            (channel, sf)
            for channel in range(config.channels)
            for sf in range(config.sf_min, config.sf_max + 1)
        ]

        self.toa = np.array(
            [
                airtime(
                    sf,
                    config.phy_payload_bytes,
                    config.bandwidth_hz,
                )
                for _, sf in self.resources
            ],
            dtype=float,
        )

        self.energy = config.tx_power_w * self.toa

        self.capacity = np.minimum(
            config.packet_budget,
            np.floor(
                config.max_load * config.period_s / self.toa
            ),
        ).astype(int)

        # A device cannot use a spreading factor whose individual
        # airtime exceeds its duty-cycle allowance over one period.
        self.capacity[
            self.toa / config.period_s > config.duty_cycle
        ] = 0

        self.weights = np.asarray(
            weights if weights is not None else [1.0],
            dtype=float,
        )

        if self.weights.ndim != 1 or len(self.weights) == 0:
            raise ValueError("weights must be a non-empty one-dimensional array")

        if not np.all(np.isfinite(self.weights)) or np.any(self.weights <= 0):
            raise ValueError("All utility weights must be finite and positive")

        self.min_sfs = np.asarray(
            min_sfs if min_sfs is not None else [7] * len(self.weights),
            dtype=int,
        )

        if self.min_sfs.shape != self.weights.shape:
            raise ValueError("min_sfs and weights must have the same length")

        if np.any(self.min_sfs < config.sf_min) or np.any(
            self.min_sfs > config.sf_max
        ):
            raise ValueError("Every minimum SF must be within configured SF limits")

        self.q = (
            1 - (1 - config.gateway_reception) ** config.gateways
        )

    def _check_device(self, i):
        if not isinstance(i, (int, np.integer)):
            raise TypeError("Device index must be an integer")

        if not 0 <= i < len(self.weights):
            raise IndexError(f"Invalid device index: {i}")

    def _check_resource(self, r):
        if not isinstance(r, (int, np.integer)):
            raise TypeError("Resource index must be an integer")

        if r < -1 or r >= len(self.resources):
            raise IndexError(f"Invalid resource index: {r}")

    def _check_counts(self, counts):
        counts = np.asarray(counts, dtype=int)

        if counts.shape != (len(self.resources),):
            raise ValueError("Invalid resource-count vector length")

        if np.any(counts < 0):
            raise ValueError("Resource counts cannot be negative")

        return counts

    def pdr(self, r, n):
        """Analytical packet delivery probability for a resource and load."""

        self._check_resource(r)

        if r == -1:
            return 0.0

        if n < 0:
            raise ValueError("Load cannot be negative")

        return float(
            self.q
            * np.exp(
                -2
                * max(n - 1, 0)
                * self.toa[r]
                / self.config.period_s
            )
        )

    def counts(self, allocation):
        """Count devices assigned to each resource."""

        allocation = np.asarray(allocation, dtype=int)

        if allocation.ndim != 1:
            raise ValueError("Allocation must be one-dimensional")

        if len(allocation) != len(self.weights):
            raise ValueError("Allocation length must match number of devices")

        if np.any(allocation < -1) or np.any(
            allocation >= len(self.resources)
        ):
            raise ValueError("Allocation contains an invalid resource index")

        return np.bincount(
            allocation[allocation >= 0],
            minlength=len(self.resources),
        )

    def feasible(self, i, r, counts):
        """Check minimum SF and remaining resource capacity."""

        self._check_device(i)
        self._check_resource(r)

        counts = self._check_counts(counts)

        if r == -1:
            return True

        sf = self.resources[r][1]

        return bool(
            sf >= self.min_sfs[i]
            and counts[r] < self.capacity[r]
        )

    def utility(self, i, r, n):
        """Weighted individual utility."""

        self._check_device(i)
        self._check_resource(r)

        if r == -1:
            return 0.0

        if n < 1:
            raise ValueError("Resource load must be at least 1")

        return float(
            self.weights[i] * self.pdr(r, n)
            - self.config.energy_coefficient * self.energy[r]
        )

    def best_response(self, i, current, counts):
        """Find the best feasible unilateral resource change."""

        self._check_device(i)
        self._check_resource(current)

        counts = self._check_counts(counts).copy()

        if current >= 0 and counts[current] < 1:
            raise ValueError(
                "Current resource is inconsistent with resource counts"
            )

        old_utility = (
            self.utility(i, current, int(counts[current]))
            if current >= 0
            else 0.0
        )

        if current >= 0:
            counts[current] -= 1

        best_resource = current
        best_utility = old_utility

        if old_utility < -1e-10:
            best_resource = -1
            best_utility = 0.0

        for resource in range(len(self.resources)):
            if self.feasible(i, resource, counts):
                new_utility = self.utility(
                    i,
                    resource,
                    int(counts[resource] + 1),
                )

                if new_utility > best_utility + 1e-10:
                    best_resource = resource
                    best_utility = new_utility

        return (
            int(best_resource),
            float(best_utility - old_utility),
        )

    def potential(self, allocation):
        """Weighted exact potential for the modeled utility function."""

        allocation = np.asarray(allocation, dtype=int)
        counts = self.counts(allocation)

        benefit = sum(
            sum(
                self.pdr(resource, load)
                for load in range(1, int(count) + 1)
            )
            for resource, count in enumerate(counts)
        )

        energy_cost = sum(
            self.config.energy_coefficient
            * self.energy[resource]
            / self.weights[i]
            for i, resource in enumerate(allocation)
            if resource >= 0
        )

        return float(benefit - energy_cost)

    def metrics(self, allocation):
        """Calculate global, critical, telemetry, energy and fairness metrics."""

        allocation = np.asarray(allocation, dtype=int)
        counts = self.counts(allocation)

        probabilities = np.array(
            [
                self.pdr(resource, counts[resource])
                if resource >= 0
                else 0.0
                for resource in allocation
            ],
            dtype=float,
        )

        utilities = np.array(
            [
                self.utility(i, resource, counts[resource])
                if resource >= 0
                else 0.0
                for i, resource in enumerate(allocation)
            ],
            dtype=float,
        )

        energies = np.array(
            [
                self.energy[resource]
                if resource >= 0
                else 0.0
                for resource in allocation
            ],
            dtype=float,
        )

        critical = self.weights > 1
        expected_received = float(probabilities.sum())

        max_load = float(
            np.max(counts * self.toa / self.config.period_s)
        )

        return {
            "pdr": float(probabilities.mean()),
            "pdr_critical": (
                float(probabilities[critical].mean())
                if critical.any()
                else None
            ),
            "pdr_telemetry": (
                float(probabilities[~critical].mean())
                if (~critical).any()
                else None
            ),
            "energy_per_received_j": (
                float(energies.sum() / expected_received)
                if expected_received > 0
                else None
            ),
            "utility_total": float(utilities.sum()),
            "jain_pdr": (
                float(
                    expected_received ** 2
                    / (
                        len(allocation)
                        * np.square(probabilities).sum()
                    )
                )
                if np.square(probabilities).sum() > 0
                else None
            ),
            "active": int((allocation >= 0).sum()),
            "max_load": max_load,
            "potential": self.potential(allocation),
        }

    def verify_equilibrium(self, allocation):
        """Return True if no device has a profitable unilateral deviation."""

        allocation = np.asarray(allocation, dtype=int)
        counts = self.counts(allocation)

        if len(allocation) == 0:
            return True

        for i, current in enumerate(allocation):
            _, gain = self.best_response(
                i,
                int(current),
                counts,
            )

            if gain > 1e-8:
                return False

        return True
