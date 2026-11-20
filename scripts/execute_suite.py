
"""Run an isolated local MQTT broker and an experiment campaign."""

import argparse
import threading

import paho.mqtt.client as mqtt
import subprocess
import sys
import time

from pathlib import Path


# ============================================================
# 1. PROJECT PATHS
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

RESULTS_DIR = ROOT / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

BROKER_SCRIPT = ROOT / "scripts" / "broker.py"
EXPERIMENT_SCRIPT = ROOT / "scripts" / "run_experiments.py"


# ============================================================
# 2. COMMAND-LINE ARGUMENTS
# ============================================================

parser = argparse.ArgumentParser(
    description="Start a local MQTT broker and run LoRaWAN experiments."
)

parser.add_argument(
    "--port",
    type=int,
    default=18883,
    help="MQTT broker TCP port.",
)

args, experiment_args = parser.parse_known_args()

if not 1 <= args.port <= 65535:
    parser.error("Port must be between 1 and 65535.")

if not BROKER_SCRIPT.exists():
    raise FileNotFoundError(
        f"Broker script not found: {BROKER_SCRIPT}"
    )

if not EXPERIMENT_SCRIPT.exists():
    raise FileNotFoundError(
        f"Experiment script not found: {EXPERIMENT_SCRIPT}"
    )


# ============================================================
# 3. BROKER LOG
# ============================================================

broker_log_path = (
    RESULTS_DIR / f"broker-{int(time.time())}-{args.port}.log"
)

broker = None
return_code = 1


# ============================================================
# 4. START BROKER
# ============================================================

with open(
    broker_log_path,
    "w",
    encoding="utf-8",
) as broker_log:

    broker = subprocess.Popen(
        [
            sys.executable,
            str(BROKER_SCRIPT),
            "--port",
            str(args.port),
        ],
        stdout=broker_log,
        stderr=subprocess.STDOUT,
        cwd=ROOT,
    )

    try:

        # ----------------------------------------------------
        # Wait until MQTT broker is ready
        # ----------------------------------------------------

        deadline = time.monotonic() + 15

        while True:

            if broker.poll() is not None:
                raise RuntimeError(
                    "Broker stopped during startup. "
                    f"Check the log: {broker_log_path}"
                )

            try:
                connected = threading.Event()
                probe = mqtt.Client(
                    callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                    client_id=f"lorawan-readiness-{time.time_ns()}",
                    protocol=mqtt.MQTTv311,
                )
                probe.on_connect = (
                    lambda client, userdata, flags, reason_code, properties:
                    connected.set() if reason_code == 0 else None
                )
                probe.connect("127.0.0.1", args.port, keepalive=5)
                probe.loop_start()
                ready = connected.wait(timeout=2)
                probe.disconnect()
                probe.loop_stop()

                if not ready:
                    raise OSError("MQTT CONNECT was not acknowledged")

                print(
                    f"MQTT broker is ready on port {args.port}.",
                    flush=True,
                )
                break

            except OSError:

                if time.monotonic() > deadline:
                    raise RuntimeError(
                        "Broker startup timed out. "
                        f"Check the log: {broker_log_path}"
                    )

                time.sleep(0.2)

        # ----------------------------------------------------
        # Execute experiment script
        # ----------------------------------------------------

        command = [
            sys.executable,
            str(EXPERIMENT_SCRIPT),
            *experiment_args,
            "--port",
            str(args.port),
        ]

        print("Starting experiment campaign...", flush=True)

        result = subprocess.run(
            command,
            cwd=ROOT,
            check=False,
        )

        return_code = result.returncode

    finally:

        # ----------------------------------------------------
        # Stop broker
        # ----------------------------------------------------

        if broker is not None and broker.poll() is None:

            print(
                "Stopping MQTT broker...",
                flush=True,
            )

            broker.terminate()

            try:
                broker.wait(timeout=8)

            except subprocess.TimeoutExpired:
                print(
                    "Broker did not stop in time. Forcing shutdown.",
                    flush=True,
                )

                broker.kill()
                broker.wait()

        print(
            f"Broker log: {broker_log_path}",
            flush=True,
        )


# ============================================================
# 5. EXIT STATUS
# ============================================================

if return_code != 0:
    print(
        f"Experiment process failed with exit code {return_code}.",
        flush=True,
    )
else:
    print(
        "Experiment campaign completed successfully.",
        flush=True,
    )

sys.exit(return_code)

