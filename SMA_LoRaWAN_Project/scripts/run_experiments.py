
"""Run reproducible LoRaWAN multi-agent simulation experiments."""

import argparse
import hashlib
import importlib.metadata
import json
import platform
import sys

from pathlib import Path
from dataclasses import replace


# ============================================================
# 1. PROJECT PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

SRC_DIR = PROJECT_ROOT / "src"
KNOWLEDGE_FILE = PROJECT_ROOT / "knowledge" / "lorawan.owl"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"

sys.path.insert(0, str(SRC_DIR))

from lorawan_sma.radio import Config, Game
from lorawan_sma.runtime import Runtime
from lorawan_sma.strategies import (
    SelfishUncoordinated,
    NashStrategy,
    DistributedConsensusStrategy,
    CentralizedOptimum,
    enumerate_small_game,
)


# ============================================================
# 2. COMMAND-LINE ARGUMENTS
# ============================================================

parser = argparse.ArgumentParser(
    description="Run LoRaWAN multi-agent simulation experiments."
)

parser.add_argument(
    "--sizes",
    nargs="+",
    type=int,
    default=[100, 500, 1000],
    help="Number of end devices.",
)

parser.add_argument(
    "--seeds",
    nargs="+",
    type=int,
    default=[11, 22, 33, 44, 55],
    help="Random seeds.",
)

parser.add_argument(
    "--scenarios",
    nargs="+",
    choices=[
        "selfish",
        "nash",
        "consensus",
        "centralized",
    ],
    default=None,
    help="Strategies to execute.",
)

parser.add_argument(
    "--failure",
    action="store_true",
    help="Execute gateway failure experiments.",
)

parser.add_argument(
    "--port",
    type=int,
    default=18883,
    help="MQTT broker TCP port.",
)

parser.add_argument(
    "--output",
    default=None,
    help="Output directory.",
)

args = parser.parse_args()


# ============================================================
# 3. VALIDATE ARGUMENTS
# ============================================================

if not args.sizes:
    parser.error("At least one device size is required.")

if any(size <= 0 for size in args.sizes):
    parser.error("All device sizes must be positive integers.")

if len(set(args.sizes)) != len(args.sizes):
    parser.error("Device sizes must not contain duplicates.")

if not args.seeds:
    parser.error("At least one random seed is required.")

if any(seed < 0 for seed in args.seeds):
    parser.error("Random seeds must be non-negative.")

if len(set(args.seeds)) != len(args.seeds):
    parser.error("Seeds must not contain duplicates.")

if not 1 <= args.port <= 65535:
    parser.error("MQTT port must be between 1 and 65535.")

if args.scenarios is None:
    scenarios = (
        ["consensus"]
        if args.failure
        else [
            "selfish",
            "nash",
            "consensus",
            "centralized",
        ]
    )
else:
    scenarios = args.scenarios

if len(set(scenarios)) != len(scenarios):
    parser.error("Scenarios must not contain duplicates.")

if args.failure and scenarios != ["consensus"]:
    parser.error(
        "Gateway failure experiments must use only "
        "the consensus strategy."
    )


# ============================================================
# 4. OUTPUT DIRECTORIES
# ============================================================

if args.output is None:
    output_name = (
        "results/failure"
        if args.failure
        else "results"
    )
else:
    output_name = args.output

output_dir = Path(output_name)

if not output_dir.is_absolute():
    output_dir = PROJECT_ROOT / output_dir

output_dir = output_dir.resolve()

output_dir.mkdir(
    parents=True,
    exist_ok=True,
)

raw_dir = output_dir / "raw"
raw_dir.mkdir(
    parents=True,
    exist_ok=True,
)

cache_dir = output_dir / "optimum_cache"
cache_dir.mkdir(
    parents=True,
    exist_ok=True,
)


# ============================================================
# 5. SOURCE HASH
# ============================================================

def calculate_source_hash():
    """
    Calculate a reproducibility hash from files that can
    affect the simulation or its MQTT execution.

    Documentation and generated figures are intentionally
    excluded so that editing them does not invalidate runs.
    """

    if not KNOWLEDGE_FILE.exists():
        raise FileNotFoundError(
            f"Knowledge base not found: {KNOWLEDGE_FILE}"
        )

    source_files = sorted(
        SRC_DIR.rglob("*.py")
    )

    relevant_files = [
        SCRIPTS_DIR / "run_experiments.py",
        SCRIPTS_DIR / "broker.py",
        KNOWLEDGE_FILE,
    ]

    requirements_file = PROJECT_ROOT / "requirements.txt"

    if requirements_file.exists():
        relevant_files.append(requirements_file)

    files = source_files + relevant_files

    digest = hashlib.sha256()

    for file_path in files:

        if not file_path.exists():
            raise FileNotFoundError(
                f"Source file not found: {file_path}"
            )

        relative_path = file_path.relative_to(PROJECT_ROOT)

        digest.update(
            str(relative_path).encode("utf-8")
        )

        digest.update(b"\0")

        digest.update(file_path.read_bytes())

        digest.update(b"\0")

    return digest.hexdigest()


source_hash = calculate_source_hash()


# ============================================================
# 6. STRATEGIES
# ============================================================

strategies = {
    "selfish": SelfishUncoordinated(),
    "nash": NashStrategy(),
    "consensus": DistributedConsensusStrategy(),
    "centralized": CentralizedOptimum(cache_dir),
}


# ============================================================
# 7. DEPENDENCY VERSIONS
# ============================================================

packages = [
    "paho-mqtt",
    "mesa",
    "owlready2",
    "amqtt",
    "networkx",
    "numpy",
    "scipy",
    "matplotlib",
    "jsonschema",
]

versions = {}

for package in packages:

    try:
        versions[package] = importlib.metadata.version(package)

    except importlib.metadata.PackageNotFoundError:
        versions[package] = "not-installed"


# ============================================================
# 8. SAVE JSON ATOMICALLY
# ============================================================

def save_json_atomic(path, data):
    """Write JSON to a temporary file and replace the target."""

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_file = path.with_suffix(
        path.suffix + ".tmp"
    )

    temporary_file.write_text(
        json.dumps(
            data,
            indent=2,
            allow_nan=False,
        ),
        encoding="utf-8",
    )

    temporary_file.replace(path)


# ============================================================
# 9. RUN EXPERIMENTS
# ============================================================

all_runs = []

for n in args.sizes:

    for seed in args.seeds:

        for strategy_name in scenarios:

            label = strategy_name

            if args.failure:
                label += "-failure"

            folder_name = (
                f"{label}-n{n}-s{seed}"
            )

            run_folder = raw_dir / folder_name

            run_folder.mkdir(
                parents=True,
                exist_ok=True,
            )

            run_file = run_folder / "run.json"

            # ------------------------------------------------
            # 9.1 REUSE COMPATIBLE EXISTING RESULTS
            # ------------------------------------------------

            data = None

            if run_file.exists():

                try:
                    previous_data = json.loads(
                        run_file.read_text(
                            encoding="utf-8"
                        )
                    )

                    compatible = (
                        previous_data.get("source_hash")
                        == source_hash
                        and previous_data.get("n") == n
                        and previous_data.get("seed") == seed
                        and previous_data.get("strategy") == label
                        and bool(previous_data.get("failure"))
                        == args.failure
                    )

                    if compatible:
                        data = previous_data

                        print(
                            f"Reusing compatible run: {run_folder}",
                            flush=True,
                        )

                    else:
                        print(
                            f"Existing run is outdated: {run_folder}",
                            flush=True,
                        )

                except (json.JSONDecodeError, OSError) as exc:
                    print(
                        f"Existing run cannot be reused: {exc}",
                        flush=True,
                    )

            # ------------------------------------------------
            # 9.2 EXECUTE NEW SIMULATION
            # ------------------------------------------------

            if data is None:

                print(
                    f"Starting {label} | devices={n} | seed={seed}",
                    flush=True,
                )

                runtime = Runtime(
                    n,
                    seed,
                    run_folder,
                    port=args.port,
                    failure=args.failure,
                )

                data = runtime.execute(
                    strategies[strategy_name],
                    label,
                )

                data["source_hash"] = source_hash

                save_json_atomic(
                    run_file,
                    data,
                )

                print(
                    f"{label} | devices={n} | seed={seed} | "
                    f"PDR={data['metrics']['pdr']:.4f} | "
                    f"rounds={data['rounds']}",
                    flush=True,
                )

            all_runs.append(data)


# ============================================================
# 10. EXPERIMENT MANIFEST
# ============================================================

manifest = {
    "python": sys.version,
    "platform": platform.platform(),
    "source_hash": source_hash,
    "versions": versions,
    "command": sys.argv,
    "runs": len(all_runs),
    "device_sizes": args.sizes,
    "seeds": args.seeds,
    "scenarios": scenarios,
    "failure_experiment": args.failure,
    "mqtt_port": args.port,
    "output_directory": str(output_dir),
    "data_kind": (
        "EXECUTED_ANALYTICAL_SIMULATION_WITH_REAL_MQTT"
    ),
}

manifest_name = (
    "manifest_failure.json"
    if args.failure
    else "manifest.json"
)

manifest_file = output_dir / manifest_name

save_json_atomic(
    manifest_file,
    manifest,
)


# ============================================================
# 11. EXACT SMALL-GAME ENUMERATION
# ============================================================

if not args.failure:

    small_game = Game(
        replace(
            Config(),
            channels=2,
            sf_max=8,
            packet_budget=2,
        ),
        [5, 1, 1, 1],
        [7] * 4,
    )

    exact_results = enumerate_small_game(
        small_game
    )

    exact_file = output_dir / "small_game_exact.json"

    save_json_atomic(
        exact_file,
        exact_results,
    )

else:
    exact_file = None


# ============================================================
# 12. COMPLETION SUMMARY
# ============================================================

print("\nExperiment campaign completed.")

print(f"Runs executed or reused: {len(all_runs)}")

print(f"Output directory: {output_dir}")

print(f"Manifest: {manifest_file}")

if exact_file is not None:
    print(f"Exact small-game result: {exact_file}")

print(f"Source hash: {source_hash}")
