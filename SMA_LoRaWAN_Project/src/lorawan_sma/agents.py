
"""Multi-agent entities for the LoRaWAN congestion-game simulator."""

from abc import ABC, abstractmethod
from collections import defaultdict

import numpy as np
import mesa

from .messaging import Message


class Agent(mesa.Agent, ABC):
    def __init__(self, model, agent_id, bus):
        super().__init__(model)
        self.agent_id = agent_id
        self.bus = bus
        self.state = {}

    def update_state(self, observation, previous_action=None):
        self.state = {
            **self.state,
            **observation,
            "previous_action": previous_action,
        }

    @abstractmethod
    def step(self):
        pass


class UtilityFunction:
    def __init__(self, game):
        self.game = game

    def evaluate(self, i, resource, count):
        return self.game.utility(i, resource, count)


class UtilityAgent(Agent):
    def __init__(self, model, agent_id, bus, utility):
        super().__init__(model, agent_id, bus)
        self.utility = utility

    def decide(self, i, current, counts):
        return self.utility.game.best_response(i, current, counts)

    def step(self):
        return self.state


class EndDeviceAgent(UtilityAgent):
    def __init__(self, model, device_id, bus, game, kb, application):
        super().__init__(
            model,
            device_id,
            bus,
            UtilityFunction(game),
        )

        self.device_id = device_id
        self.kb = kb
        self.application = application

        self.rule = kb.query(
            application,
            int(game.min_sfs[device_id]),
        )

        self.observations = 0

        bus.register(
            f"application/{application}/device/{device_id}/event/up",
            self.on_measurement,
        )

        bus.register(
            f"device/{device_id}/decide",
            self.on_decide,
        )

    def on_measurement(self, topic, message):
        self.update_state(
            {"observation": message["value"]},
            self.state.get("allocation", -1),
        )

        self.observations += 1

        self.bus.reply(
            message,
            {
                "observed": True,
                "weight": self.rule["weight"],
            },
            str(self.device_id),
        )

    def on_decide(self, topic, message):
        value = message["value"]

        counts = np.asarray(value["counts"], dtype=int)
        current = int(value["current"])

        self.update_state(
            value,
            self.state.get("allocation", -1),
        )

        choice, gain = self.decide(
            self.device_id,
            current,
            counts,
        )

        self.bus.reply(
            message,
            {
                "choice": int(choice),
                "gain": float(gain),
            },
            str(self.device_id),
        )


class Sensor:
    def __init__(self, device_id, application, bus):
        self.device_id = device_id
        self.application = application
        self.bus = bus

    def measure(self, value):
        return self.bus.request(
            f"application/{self.application}/device/"
            f"{self.device_id}/event/up",
            {
                "value": value,
                "unit": "synthetic",
            },
            source=f"sensor-{self.device_id}",
        )


class Actuator:
    def __init__(self, device_id, bus):
        self.device_id = device_id
        self.bus = bus
        self.resource = -1
        self.seen = {}

        bus.register(
            f"device/{device_id}/command/down",
            self.on_command,
        )

    def on_command(self, topic, message):
        correlation = message.get("correlation")

        if not correlation:
            raise ValueError(
                "Actuator command has no correlation ID"
            )

        value = message.get("value", {})

        if "resource" not in value:
            raise ValueError(
                "Actuator command does not contain a resource"
            )

        resource = int(value["resource"])

        if resource < -1:
            raise ValueError("Invalid actuator resource")

        # Absolute resource assignment is idempotent.
        self.resource = resource
        self.seen[correlation] = resource

        self.bus.publish(
            f"device/{self.device_id}/state",
            Message(
                f"actuator-{self.device_id}",
                {"resource": self.resource},
                kind="ack",
            ),
            retain=True,
            correlation=correlation,
        )


class GatewayAgent(UtilityAgent):
    def __init__(self, model, gw_id, bus, game):
        super().__init__(
            model,
            gw_id,
            bus,
            UtilityFunction(game),
        )

        self.estimate = None
        self.history = defaultdict(dict)
        self.members = []

        bus.register(
            f"gateway/{gw_id}/init",
            self.on_init,
        )

        bus.register(
            f"gateway/{gw_id}/mix",
            self.on_mix,
        )

        bus.register(
            "lora/consensus/estimate/+",
            self.on_estimate,
        )

    def on_estimate(self, topic, message):
        value = message["value"]

        epoch = int(value["epoch"])
        iteration = int(value["iteration"])
        gateway = int(value["gateway"])

        estimate = np.asarray(
            value["estimate"],
            dtype=float,
        )

        self.history[(epoch, iteration)][gateway] = estimate

    def announce(self, epoch, iteration):
        if self.estimate is None:
            raise RuntimeError(
                "Gateway estimate has not been initialized"
            )

        self.bus.publish(
            f"lora/consensus/estimate/{self.agent_id}",
            Message(
                str(self.agent_id),
                {
                    "gateway": int(self.agent_id),
                    "epoch": int(epoch),
                    "iteration": int(iteration),
                    "estimate": self.estimate.tolist(),
                },
            ),
        )

    def on_init(self, topic, message):
        value = message["value"]

        self.members = [
            int(member) for member in value["members"]
        ]

        if not self.members:
            raise ValueError(
                "Consensus requires at least one active gateway"
            )

        if self.agent_id not in self.members:
            raise ValueError(
                "Gateway is not part of the active consensus group"
            )

        local_allocations = [
            int(resource)
            for resource in value["local_allocations"]
            if int(resource) >= 0
        ]

        self.estimate = np.bincount(
            local_allocations,
            minlength=len(self.utility.game.resources),
        ).astype(float)

        epoch = int(value["epoch"])

        self.announce(epoch, 0)

        self.bus.reply(
            message,
            {"ready": True},
            str(self.agent_id),
        )

    def on_mix(self, topic, message):
        value = message["value"]

        epoch = int(value["epoch"])
        iteration = int(value["iteration"])

        if self.estimate is None:
            raise RuntimeError(
                "Gateway consensus was not initialized"
            )

        if not self.members:
            raise RuntimeError(
                "Gateway has no active consensus members"
            )

        if iteration < 1:
            raise ValueError("Consensus iteration must be positive")

        previous = self.history.get(
            (epoch, iteration - 1),
            {},
        )

        position = self.members.index(self.agent_id)

        neighbor = self.members[
            (position + 1) % len(self.members)
        ]

        if neighbor not in previous:
            self.bus.reply(
                message,
                {"missing": True},
                str(self.agent_id),
            )
            return

        neighbor_estimate = previous[neighbor]

        if neighbor_estimate.shape != self.estimate.shape:
            raise ValueError(
                "Consensus estimate dimensions do not match"
            )

        self.estimate = (
            0.5 * self.estimate
            + 0.5 * neighbor_estimate
        )

        self.announce(epoch, iteration)

        self.bus.reply(
            message,
            {
                "estimate": self.estimate.tolist(),
            },
            str(self.agent_id),
        )


class NetworkServerAgent(UtilityAgent):
    """
    Serial allocation manager.

    Every commit checks the shared capacity constraint and waits
    for the corresponding actuator acknowledgement.
    """

    def __init__(self, model, bus, game):
        super().__init__(
            model,
            "network-server",
            bus,
            UtilityFunction(game),
        )

        self.allocation = []

    def commit(self, i, r):
        i = int(i)
        r = int(r)

        game = self.utility.game

        if not 0 <= i < len(self.allocation):
            raise IndexError(
                f"Invalid device index: {i}"
            )

        if r < -1 or r >= len(game.resources):
            raise ValueError(
                f"Invalid resource index: {r}"
            )

        counts = game.counts(self.allocation)

        current = int(self.allocation[i])

        # Remove the device's current resource before checking
        # the proposed allocation.
        if current >= 0:
            counts[current] -= 1

        if not game.feasible(i, r, counts):
            raise RuntimeError(
                f"Allocation rejected: device={i}, "
                f"resource={r}, capacity constraint violated"
            )

        reply = self.bus.request(
            f"device/{i}/command/down",
            {"resource": r},
            source=self.agent_id,
        )

        acknowledged_resource = int(
            reply["value"]["resource"]
        )

        if acknowledged_resource != r:
            raise RuntimeError(
                f"Actuator state mismatch for device {i}: "
                f"requested={r}, received={acknowledged_resource}"
            )

        # Update server allocation only after acknowledgement.
        self.allocation[i] = r

        self.bus.publish(
            f"lora/consensus/0/choice/{i}",
            Message(
                str(i),
                {"resource": r},
            ),
        )

        return True


class ApplicationAgent(UtilityAgent):
    def __init__(self, model, app, bus, game, kb):
        super().__init__(
            model,
            app,
            bus,
            UtilityFunction(game),
        )

        self.application = app
        self.rule = kb.query(app)

        bus.publish(
            f"application/{app}/policy",
            Message(
                app,
                self.rule,
            ),
            retain=True,
        )
