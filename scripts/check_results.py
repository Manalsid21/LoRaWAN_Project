
"""Validate experiment outputs, mathematical constraints and MQTT traces."""

import json
import math
import sys

from pathlib import Path

import numpy as np

from jsonschema import (
    Draft202012Validator,
    FormatChecker,
)


# ============================================================
# 1. PROJECT PATHS AND IMPORTS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

SRC_DIR = PROJECT_ROOT / "src"
RESULTS_DIR = PROJECT_ROOT / "results"

sys.path.insert(
    0,
    str(SRC_DIR),
)

from lorawan_sma.radio import Config, Game
from lorawan_sma.knowledge import KnowledgeBase


# ============================================================
# 2. VALIDATION HELPERS
# ============================================================

def require(condition, message):
    """Raise an explicit error when a validation condition fails."""

    if not condition:
        raise RuntimeError(message)


def close_enough(actual, expected, tolerance=1e-6):
    """Compare two finite numeric values."""

    try:
        actual = float(actual)
        expected = float(expected)
    except (TypeError, ValueError):
        return False

    return (
        math.isfinite(actual)
        and math.isfinite(expected)
        and abs(actual - expected) <= tolerance
    )


def load_json(path):
    """Load a JSON file and report its path on failure."""

    try:
        return json.loads(
            path.read_text(encoding="utf-8")
        )

    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            f"Cannot read JSON file: {path}"
        ) from exc


# ============================================================
# 3. LOAD KNOWLEDGE BASE
# ============================================================

def load_minimum_sf():
    """
    Obtain the minimum SF from the project's OWL knowledge base.

    The current runtime applies the telemetry minimum SF to
    all devices. This function follows that same configuration.
    """

    ontology_path = (
        PROJECT_ROOT / "knowledge" / "lorawan.owl"
    )

    require(
        ontology_path.exists(),
        f"OWL knowledge base not found: {ontology_path}",
    )

    knowledge = KnowledgeBase(ontology_path)

    telemetry_rule = knowledge.query("telemetry")

    minimum_sf = int(
        telemetry_rule["minimum_sf"]
    )

    return minimum_sf


# ============================================================
# 4. VALIDATE ONE RUN
# ============================================================

def validate_run(
    run_path,
    validator,
    minimum_sf,
):
    """Validate one run.json and its associated MQTT trace."""

    data = load_json(run_path)

    required_fields = [
        "params",
        "weights",
        "n",
        "seed",
        "allocation",
        "metrics",
        "strategy",
        "mqtt_errors",
        "resources",
        "capacity",
        "airtime_s",
    ]

    for field in required_fields:
        require(
            field in data,
            f"{field} missing in {run_path}",
        )

    n = int(data["n"])

    require(
        n > 0,
        f"Invalid device count in {run_path}",
    )

    weights = np.asarray(
        data["weights"],
        dtype=float,
    )

    allocation = np.asarray(
        data["allocation"],
        dtype=int,
    )

    require(
        len(weights) == n,
        f"Weight count does not match n in {run_path}",
    )

    require(
        len(allocation) == n,
        f"Allocation length does not match n in {run_path}",
    )

    require(
        np.all(np.isfinite(weights))
        and np.all(weights > 0),
        f"Invalid weights in {run_path}",
    )

    require(
        np.all(allocation >= -1),
        f"Invalid negative resource index in {run_path}",
    )

    require(
        not data["mqtt_errors"],
        f"MQTT errors found in {run_path}: "
        f"{data['mqtt_errors']}",
    )

    # --------------------------------------------------------
    # Reconstruct the game from saved parameters
    # --------------------------------------------------------

    config = Config(
        **data["params"]
    )

    game = Game(
        config,
        weights,
        [minimum_sf] * n,
    )

    # --------------------------------------------------------
    # Gateway failure configuration
    # --------------------------------------------------------

    failure_info = data.get("failure") or {}

    if failure_info:

        require(
            "remaining_gateways" in failure_info,
            f"remaining_gateways missing in {run_path}",
        )

        remaining_gateways = int(
            failure_info["remaining_gateways"]
        )

        require(
            1 <= remaining_gateways < config.gateways,
            f"Invalid remaining gateway count in {run_path}",
        )

        game.q = (
            1
            - (
                1 - config.gateway_reception
            ) ** remaining_gateways
        )

    # --------------------------------------------------------
    # Resource and capacity consistency
    # --------------------------------------------------------

    require(
        data["resources"] == [
            list(resource)
            for resource in game.resources
        ]
        or data["resources"] == game.resources,
        f"Resource mapping mismatch in {run_path}",
    )

    saved_capacity = np.asarray(
        data["capacity"],
        dtype=int,
    )

    require(
        np.array_equal(saved_capacity, game.capacity),
        f"Capacity mismatch in {run_path}",
    )

    saved_airtime = np.asarray(
        data["airtime_s"],
        dtype=float,
    )

    require(
        len(saved_airtime) == len(game.toa),
        f"Airtime vector length mismatch in {run_path}",
    )

    require(
        np.allclose(
            saved_airtime,
            game.toa,
            rtol=0,
            atol=1e-9,
        ),
        f"Airtime mismatch in {run_path}",
    )

    # --------------------------------------------------------
    # Capacity constraints
    # --------------------------------------------------------

    counts = game.counts(allocation)

    require(
        np.all(counts <= game.capacity),
        f"Capacity constraint violated in {run_path}",
    )

    for i, resource in enumerate(allocation):

        if resource >= 0:
            require(
                resource < len(game.resources),
                f"Invalid resource index for device {i} in {run_path}",
            )

            require(
                game.resources[resource][1] >= game.min_sfs[i],
                f"Minimum SF constraint violated for device {i} "
                f"in {run_path}",
            )

    # --------------------------------------------------------
    # Recalculate and compare metrics
    # --------------------------------------------------------

    calculated_metrics = game.metrics(
        allocation
    )

    saved_metrics = data["metrics"]

    for key, calculated_value in calculated_metrics.items():

        require(
            key in saved_metrics,
            f"Metric {key} missing in {run_path}",
        )

        saved_value = saved_metrics[key]

        if calculated_value is None:
            require(
                saved_value is None,
                f"Metric {key} should be null in {run_path}",
            )

        else:
            require(
                close_enough(
                    saved_value,
                    calculated_value,
                ),
                f"Metric mismatch for {key} in {run_path}: "
                f"saved={saved_value}, "
                f"calculated={calculated_value}",
            )

    # --------------------------------------------------------
    # Equilibrium verification
    # --------------------------------------------------------

    strategy = data["strategy"]

    equilibrium_strategies = [
        "nash",
        "consensus",
        "consensus-failure",
    ]

    if strategy in equilibrium_strategies:

        require(
            data.get("converged") is True,
            f"Convergence not verified in {run_path}",
        )

        require(
            data.get("equilibrium_verified") is True,
            f"Equilibrium certificate missing in {run_path}",
        )

        require(
            game.verify_equilibrium(allocation),
            f"Equilibrium verification failed in {run_path}",
        )

    # --------------------------------------------------------
    # Potential monotonicity for fixed-membership runs
    # --------------------------------------------------------

    if strategy in ["nash", "consensus"]:

        history = data.get("history", [])

        potentials = [
            item["potential"]
            for item in history
            if "potential" in item
        ]

        require(
            len(potentials) > 0,
            f"No potential history found in {run_path}",
        )

        require(
            all(
                current >= previous - 1e-9
                for previous, current in zip(
                    potentials,
                    potentials[1:],
                )
            ),
            f"Potential decreased in {run_path}",
        )

    # --------------------------------------------------------
    # Validate MQTT trace and actual Last Will
    # --------------------------------------------------------

    mqtt_path = run_path.parent / "mqtt.jsonl"

    require(
        mqtt_path.exists(),
        f"MQTT trace not found: {mqtt_path}",
    )

    checked_messages = 0
    lwt_received = False

    with mqtt_path.open(
        encoding="utf-8"
    ) as mqtt_file:

        for line_number, line in enumerate(
            mqtt_file,
            start=1,
        ):

            if not line.strip():
                continue

            try:
                event = json.loads(line)

            except json.JSONDecodeError as exc:
                raise RuntimeError(
                    f"Invalid MQTT JSON at "
                    f"{mqtt_path}:{line_number}"
                ) from exc

            require(
                "payload" in event,
                f"Payload missing at {mqtt_path}:{line_number}",
            )

            payload = event["payload"]

            validator.validate(payload)

            checked_messages += 1

            if (
                payload.get("kind") == "lwt"
                and payload.get("value") == "offline"
            ):
                lwt_received = True

    # --------------------------------------------------------
    # Failure-specific checks
    # --------------------------------------------------------

    if strategy == "consensus-failure":

        require(
            bool(failure_info),
            f"Failure metadata missing in {run_path}",
        )

        require(
            lwt_received,
            f"Actual MQTT LWT message not found in {mqtt_path}",
        )

        require(
            failure_info.get("lwt_received") is True,
            f"Failure metadata does not confirm LWT in {run_path}",
        )

    return {
        "messages_checked": checked_messages,
        "lwt_received": lwt_received,
        "strategy": strategy,
        "n": n,
        "seed": data["seed"],
    }


# ============================================================
# 5. MAIN VALIDATION
# ============================================================

def main():

    schema_path = (
        PROJECT_ROOT
        / "Dossier_Conception"
        / "messages.schema.json"
    )

    require(
        schema_path.exists(),
        f"Message schema not found: {schema_path}",
    )

    schema = load_json(schema_path)

    validator = Draft202012Validator(
        schema,
        format_checker=FormatChecker(),
    )

    main_raw_dir = RESULTS_DIR / "raw"

    failure_raw_dir = (
        RESULTS_DIR / "failure" / "raw"
    )

    require(
        main_raw_dir.exists(),
        f"Main results directory not found: {main_raw_dir}",
    )

    require(
        failure_raw_dir.exists(),
        f"Failure results directory not found: {failure_raw_dir}",
    )

    main_runs = sorted(
        main_raw_dir.glob("*/run.json")
    )

    failure_runs = sorted(
        failure_raw_dir.glob("*/run.json")
    )

    # --------------------------------------------------------
    # Expected experiment campaign
    # --------------------------------------------------------

    EXPECTED_MAIN_RUNS = 60
    EXPECTED_FAILURE_RUNS = 5

    require(
        len(main_runs) == EXPECTED_MAIN_RUNS,
        f"Expected {EXPECTED_MAIN_RUNS} main runs, "
        f"found {len(main_runs)}",
    )

    require(
        len(failure_runs) == EXPECTED_FAILURE_RUNS,
        f"Expected {EXPECTED_FAILURE_RUNS} failure runs, "
        f"found {len(failure_runs)}",
    )

    # --------------------------------------------------------
    # Read the minimum SF from OWL
    # --------------------------------------------------------

    minimum_sf = load_minimum_sf()

    # --------------------------------------------------------
    # Validate all runs
    # --------------------------------------------------------

    results = []

    for run_path in main_runs + failure_runs:

        result = validate_run(
            run_path,
            validator,
            minimum_sf,
        )

        result["file"] = str(
            run_path.relative_to(PROJECT_ROOT)
        )

        results.append(result)

        print(
            "Validated: "
            f"{result['strategy']} | "
            f"devices={result['n']} | "
            f"seed={result['seed']}",
            flush=True,
        )

    # --------------------------------------------------------
    # Verify the failure campaign
    # --------------------------------------------------------

    failure_results = [
        result
        for result in results
        if result["strategy"] == "consensus-failure"
    ]

    actual_lwt_runs = sum(
        1
        for result in failure_results
        if result["lwt_received"]
    )

    require(
        len(failure_results) == EXPECTED_FAILURE_RUNS,
        "Unexpected number of consensus-failure runs.",
    )

    require(
        actual_lwt_runs == EXPECTED_FAILURE_RUNS,
        f"Expected {EXPECTED_FAILURE_RUNS} runs with actual LWT, "
        f"found {actual_lwt_runs}",
    )

    # --------------------------------------------------------
    # Create validation report
    # --------------------------------------------------------

    checked_messages = sum(
        result["messages_checked"]
        for result in results
    )

    report = {
        "runs_checked": len(results),
        "main_runs_checked": len(main_runs),
        "failure_runs_checked": len(failure_runs),
        "failure_runs_with_actual_lwt": actual_lwt_runs,
        "mqtt_messages_schema_checked": checked_messages,
        "minimum_sf_from_ontology": minimum_sf,
        "checks": {
            "json_schema": "passed",
            "resource_mapping": "passed",
            "capacity_constraints": "passed",
            "minimum_sf_constraints": "passed",
            "metrics_recalculation": "passed",
            "equilibrium_certificates": "passed",
            "potential_monotonicity": "passed",
            "actual_mqtt_lwt": "passed",
        },
        "status": "passed",
    }

    output_path = (
        RESULTS_DIR / "validation.json"
    )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = output_path.with_suffix(
        ".json.tmp"
    )

    temporary_path.write_text(
        json.dumps(
            report,
            indent=2,
            allow_nan=False,
        ),
        encoding="utf-8",
    )

    temporary_path.replace(output_path)

    print("\nValidation completed successfully.")

    print(
        json.dumps(
            report,
            indent=2,
        )
    )


# ============================================================
# 6. ENTRY POINT
# ============================================================

if __name__ == "__main__":
    main()
