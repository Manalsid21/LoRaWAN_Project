
"""Real MQTT 3.1.1 broker for local LoRaWAN experiment reproduction."""

import argparse
import asyncio
import signal
import sys

from amqtt.broker import Broker


# ============================================================
# 1. COMMAND-LINE ARGUMENTS
# ============================================================

parser = argparse.ArgumentParser(
    description="Start a local AMQTT broker."
)

parser.add_argument(
    "--port",
    type=int,
    default=18883,
    help="TCP port used by the MQTT broker.",
)

args = parser.parse_args()

if not 1 <= args.port <= 65535:
    parser.error("Port must be between 1 and 65535.")


# ============================================================
# 2. BROKER CONFIGURATION
# ============================================================

async def main():

    broker = Broker({
        "listeners": {
            "default": {
                "type": "tcp",
                "bind": f"127.0.0.1:{args.port}",
            }
        },
        "plugins": {
            "amqtt.plugins.authentication.AnonymousAuthPlugin": {
                "allow_anonymous": True,
            }
        },
    })

    await broker.start()

    print(
        f"MQTT broker listening on 127.0.0.1:{args.port}",
        flush=True,
    )

    loop = asyncio.get_running_loop()
    stop = asyncio.Event()

    # --------------------------------------------------------
    # Handle shutdown signals
    # --------------------------------------------------------

    def handle_signal(signum, frame):
        loop.call_soon_threadsafe(stop.set)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, handle_signal)
        except (OSError, ValueError):
            pass

    try:
        await stop.wait()

    finally:
        await broker.shutdown()

        print(
            "MQTT broker stopped.",
            flush=True,
        )


# ============================================================
# 3. ENTRY POINT
# ============================================================

if __name__ == "__main__":

    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        print("MQTT broker interrupted.", flush=True)

    except Exception as exc:
        print(
            f"MQTT broker error: {exc}",
            file=sys.stderr,
            flush=True,
        )
        raise
