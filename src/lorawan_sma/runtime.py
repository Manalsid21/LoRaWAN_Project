
"""Runtime orchestration for the LoRaWAN multi-agent simulator."""

from dataclasses import asdict, replace
from pathlib import Path
import json
import threading
import time
import uuid

import mesa
import numpy as np

from .agents import (
    EndDeviceAgent,
    Sensor,
    Actuator,
    GatewayAgent,
    ApplicationAgent,
    NetworkServerAgent,
)
from .knowledge import KnowledgeBase
from .messaging import MqttClient
from .radio import Config, Game
from .strategies import ConsensusAlgorithm


class Runtime:
    """Coordinate agents, MQTT communication and game execution."""

    def __init__(
        self,
        n,
        seed,
        outdir,
        config=Config(),
        host="127.0.0.1",
        port=18883,
        failure=False,
    ):
        if not isinstance(n, int) or n < 1:
            raise ValueError("Number of devices must be a positive integer")

        if failure and config.gateways < 2:
            raise ValueError(
                "Gateway failure scenario requires at least two gateways"
            )

        self.root = Path(__file__).resolve().parents[2]
        self.outdir = Path(outdir)
        self.outdir.mkdir(parents=True, exist_ok=True)

        self.rng = np.random.default_rng(seed)
        self.model = mesa.Model(rng=seed)

        self.n = n
        self.seed = seed
        self.failure = failure
        self.host = host
        self.port = port

        self.kb = KnowledgeBase(
            self.root / "knowledge" / "lorawan.owl"
        )

        telemetry_rule = self.kb.query("telemetry")
        alarm_rule = self.kb.query("alarm")

        config = replace(
            config,
            duty_cycle=telemetry_rule["duty_cycle"],
        )

        self.game_config = config

        # Application criticality weights.
        weights = np.full(
            n,
            telemetry_rule["weight"],
            dtype=float,
        )

        alarm_count = max(1, n // 5)

        alarm_indices = self.rng.choice(
            n,
            size=alarm_count,
            replace=False,
        )

        weights[alarm_indices] = alarm_rule["weight"]

        minimum_sf = np.full(
            n,
            telemetry_rule["minimum_sf"],
            dtype=int,
        )

        self.game = Game(
            config,
            weights,
            minimum_sf,
        )

        self.prefix = "study/" + uuid.uuid4().hex[:12]

        self.bus = None
        self.devices = []
        self.actuators = []
        self.apps = []

        self.gw_buses = {}
        self.gateways = {}
        self.active_gateways = []

        self.server = None

        self.offline = threading.Event()
        self.failure_record = {}
        self.trace = []

        self._closed = False

        try:
            self.bus = MqttClient(
                "runtime",
                self.prefix,
                host,
                port,
                self.outdir / "mqtt.jsonl",
            )

            self.bus.register(
                "sma/agent/1/statut",
                self._on_gateway_offline,
            )

            # End-device agents and their actuators.
            for i in range(n):
                application = (
                    "alarm"
                    if weights[i] > 1
                    else "telemetry"
                )

                device = EndDeviceAgent(
                    self.model,
                    i,
                    self.bus,
                    self.game,
                    self.kb,
                    application,
                )

                actuator = Actuator(
                    i,
                    self.bus,
                )

                self.devices.append(device)
                self.actuators.append(actuator)

            self.server = NetworkServerAgent(
                self.model,
                self.bus,
                self.game,
            )

            self.server.allocation = [-1] * n

            # Application agents publish retained policies.
            self.apps = [
                ApplicationAgent(
                    self.model,
                    application,
                    self.bus,
                    self.game,
                    self.kb,
                )
                for application in ("alarm", "telemetry")
            ]

            # Each gateway owns an independent MQTT session.
            self.active_gateways = list(
                range(config.gateways)
            )

            for gateway_id in self.active_gateways:
                gateway_bus = MqttClient(
                    str(gateway_id),
                    self.prefix,
                    host,
                    port,
                )

                self.gw_buses[gateway_id] = gateway_bus

                self.gateways[gateway_id] = GatewayAgent(
                    self.model,
                    gateway_id,
                    gateway_bus,
                    self.game,
                )

            # Generate synthetic application measurements.
            for i in range(n):
                application = (
                    "alarm"
                    if weights[i] > 1
                    else "telemetry"
                )

                sensor = Sensor(
                    i,
                    application,
                    self.bus,
                )

                sensor.measure(float(i % 20))

        except Exception:
            self.close()
            raise

    def _on_gateway_offline(self, topic, message):
        """Detect the actual Last Will of gateway 1."""

        if (
            message.get("value") == "offline"
            and message.get("kind") == "lwt"
        ):
            self.offline.set()

    def apply(self, allocation):
        """Apply an allocation through the network server."""

        if len(allocation) != self.n:
            raise ValueError(
                "Allocation length must equal the number of devices"
            )

        for i, resource in enumerate(allocation):
            self.server.commit(
                i,
                int(resource),
            )

    def random_feasible(self):
        """Generate a seeded random feasible initial allocation."""

        game = self.game

        counts = np.zeros(
            len(game.resources),
            dtype=int,
        )

        allocation = [-1] * self.n

        for i in self.rng.permutation(self.n):
            choices = [
                resource
                for resource in range(len(game.resources))
                if game.feasible(i, resource, counts)
            ]

            if choices:
                resource = int(
                    self.rng.choice(choices)
                )

                allocation[i] = resource
                counts[resource] += 1

        self.apply(allocation)

        return allocation

    def _handle_gateway_failure(self, round_id):
        """Trigger and verify an actual broker Last Will."""

        if 1 not in self.gw_buses:
            raise RuntimeError(
                "Gateway 1 is not available for the failure scenario"
            )

        if 1 not in self.active_gateways:
            raise RuntimeError(
                "Gateway 1 has already been removed"
            )

        start = time.perf_counter()

        # Close the gateway TCP connection without MQTT DISCONNECT.
        self.gw_buses[1].abort()

        if not self.offline.wait(timeout=8):
            raise RuntimeError(
                "Actual broker Last Will was not received "
                "within 8 seconds"
            )

        self.active_gateways.remove(1)

        remaining = len(self.active_gateways)

        if remaining < 1:
            raise RuntimeError(
                "No active gateways remain after failure"
            )

        # Recompute the simplified reception probability.
        self.game.q = (
            1
            - (
                1 - self.game.config.gateway_reception
            ) ** remaining
        )

        self.failure_record = {
            "failed_gateway": 1,
            "at_round": round_id,
            "lwt_received": True,
            "detection_wall_s": (
                time.perf_counter() - start
            ),
            "remaining_gateways": remaining,
            "repartition": (
                "modulo surviving gateway count"
            ),
        }

    def _actual_gain(self, device, current, proposed, counts):
        """Recalculate the proposed unilateral utility improvement."""

        game = self.game

        counts = np.asarray(
            counts,
            dtype=int,
        ).copy()

        if current >= 0:
            old_utility = game.utility(
                device,
                current,
                int(counts[current]),
            )

            counts[current] -= 1
        else:
            old_utility = 0.0

        if not game.feasible(
            device,
            proposed,
            counts,
        ):
            return float("-inf")

        if proposed == -1:
            new_utility = 0.0
        else:
            new_utility = game.utility(
                device,
                proposed,
                int(counts[proposed] + 1),
            )

        return float(new_utility - old_utility)

    def adapt(self, consensus=False):
        """Run sequential best-response adaptation."""

        game = self.game

        self.random_feasible()

        history = [
            game.metrics(self.server.allocation)
        ]

        total_moves = 0
        converged = False
        cursor = 0

        algorithm = ConsensusAlgorithm(
            game.config.consensus_tol
        )

        epoch = 0
        round_id = 0

        for round_id in range(
            1,
            game.config.max_rounds + 1,
        ):
            # Inject gateway failure during consensus experiments.
            if (
                consensus
                and self.failure
                and round_id == 2
            ):
                self._handle_gateway_failure(round_id)

            exact_counts = game.counts(
                self.server.allocation
            )

            if consensus:
                epoch += 1

                estimated_counts, iterations, error = (
                    algorithm.estimate(
                        self,
                        epoch,
                    )
                )

                if not np.array_equal(
                    estimated_counts,
                    exact_counts,
                ):
                    raise RuntimeError(
                        "Consensus estimate does not match "
                        "the exact resource counts"
                    )

                counts = estimated_counts.copy()

            else:
                counts = exact_counts.copy()

            changed = 0
            checked = 0

            for offset in range(self.n):
                device = (cursor + offset) % self.n

                current = int(
                    self.server.allocation[device]
                )

                reply = self.bus.request(
                    f"device/{device}/decide",
                    {
                        "counts": counts.tolist(),
                        "current": current,
                    },
                )

                proposal = reply["value"]

                proposed = int(
                    proposal["choice"]
                )

                reported_gain = float(
                    proposal["gain"]
                )

                checked += 1

                if proposed == current:
                    continue

                if proposed < -1 or proposed >= len(game.resources):
                    raise RuntimeError(
                        f"Agent {device} proposed invalid resource {proposed}"
                    )

                if reported_gain <= 1e-9:
                    continue

                # Recalculate against the latest allocation.
                fresh_counts = game.counts(
                    self.server.allocation
                )

                actual_gain = self._actual_gain(
                    device,
                    current,
                    proposed,
                    fresh_counts,
                )

                if actual_gain <= 1e-9:
                    continue

                # Commit performs an independent capacity check.
                self.server.commit(
                    device,
                    proposed,
                )

                # Update local counts only after successful commit.
                if current >= 0:
                    counts[current] -= 1

                if proposed >= 0:
                    counts[proposed] += 1

                changed += 1
                total_moves += 1

                if (
                    consensus
                    and changed >= game.config.control_budget
                ):
                    break

            cursor = (cursor + checked) % self.n

            metric = game.metrics(
                self.server.allocation
            )

            metric.update(
                round=round_id,
                moves=changed,
                checked=checked,
                active_gateways=len(self.active_gateways),
            )

            history.append(metric)

            if changed == 0 and checked == self.n:
                converged = True
                break

        equilibrium_verified = game.verify_equilibrium(
            self.server.allocation
        )

        if converged and not equilibrium_verified:
            raise RuntimeError(
                "Algorithm reported convergence "
                "without a verified Nash equilibrium"
            )

        return {
            "rounds": round_id,
            "converged": converged,
            "equilibrium_verified": equilibrium_verified,
            "moves": total_moves,
            "history": history,
            "consensus_iterations": algorithm.total_iterations,
            "consensus_final_disagreement": algorithm.last_error,
            "failure": self.failure_record,
        }

    def execute(self, strategy, name):
        """Execute a strategy and persist its experiment record."""

        if self._closed:
            raise RuntimeError(
                "Cannot execute a strategy on a closed runtime"
            )

        start = time.perf_counter()

        try:
            data = strategy.run(self)

            # Close every MQTT session before finalizing the run record so
            # disconnect/LWT-related errors are included in validation.
            self.close()

            mqtt_errors = []
            if self.bus is not None:
                mqtt_errors.extend(self.bus.errors)
            for gateway_bus in self.gw_buses.values():
                mqtt_errors.extend(gateway_bus.errors)

            mqtt_published = sum(
                client.sent
                for client in [self.bus, *self.gw_buses.values()]
                if client is not None
            )
            mqtt_received = sum(
                client.received
                for client in [self.bus, *self.gw_buses.values()]
                if client is not None
            )

            data.update(
                n=self.n,
                seed=self.seed,
                strategy=name,
                params=asdict(self.game.config),
                metrics=self.game.metrics(
                    self.server.allocation
                ),
                allocation=list(self.server.allocation),
                weights=self.game.weights.tolist(),
                resources=self.game.resources,
                capacity=self.game.capacity.tolist(),
                airtime_s=self.game.toa.tolist(),
                wall_seconds=time.perf_counter() - start,
                transport="real MQTT 3.1.1 over TCP",
                radio=(
                    "analytical simulated expectations, "
                    "not measured packets"
                ),
                mqtt_published=mqtt_published,
                mqtt_received=mqtt_received,
                mqtt_errors=mqtt_errors,
            )

            if mqtt_errors:
                raise RuntimeError(
                    "MQTT errors detected: "
                    + repr(mqtt_errors)
                )

            output_path = self.outdir / "run.json"

            temporary_path = output_path.with_suffix(".tmp")

            temporary_path.write_text(
                json.dumps(
                    data,
                    indent=2,
                    allow_nan=False,
                ),
                encoding="utf-8",
            )

            temporary_path.replace(output_path)

            return data

        finally:
            self.close()

    def close(self):
        """Close all healthy MQTT sessions and release resources."""

        if self._closed:
            return

        self._closed = True

        # Close every gateway session, including a gateway removed from
        # active_gateways after a simulated failure. An aborted client has
        # its own idempotent close guard in MqttClient.close().
        for gateway_id, gateway_bus in list(self.gw_buses.items()):
            try:
                gateway_bus.close()
            except Exception as exc:
                if self.bus is not None:
                    self.bus.errors.append(
                        f"Gateway {gateway_id} close error: {exc}"
                    )

        # Close the main runtime session.
        if self.bus is not None:
            try:
                self.bus.close()
            except Exception as exc:
                self.bus.errors.append(
                    f"Runtime MQTT close error: {exc}"
                )
