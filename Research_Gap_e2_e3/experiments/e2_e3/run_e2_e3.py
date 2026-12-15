#!/usr/bin/env python3
"""LoRaWAN E2/E3 experimental runner.
E2 varies the fraction of critical devices; E3 varies resource capacity.
"""
import argparse
import csv
from dataclasses import asdict, replace
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import uuid

# Keep bytecode caches out of the reference source tree.
sys.dont_write_bytecode = True


def original_fingerprint(root):
    """Compute a reproducible fingerprint of the reference model."""
    paths = sorted((root / 'src').rglob('*.py'))
    paths += [root / 'knowledge' / 'lorawan.owl', root / 'scripts' / 'broker.py']
    digest = hashlib.sha256()
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(f'Reference file not found: {path}')
        digest.update(str(path.relative_to(root)).encode('utf-8'))
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def start_broker_if_needed(project, port, output):
    if port != 18883:
        raise ValueError('The bundled broker listens on TCP port 18883.')
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.5):
            print('Existing local broker detected: reusing it.', flush=True)
            return None, None
    except OSError:
        pass
    log = (output / 'broker.log').open('w', encoding='utf-8')
    proc = subprocess.Popen(
        [sys.executable, str(project / 'scripts' / 'broker.py')],
        cwd=str(output), stdout=log, stderr=subprocess.STDOUT
    )
    for _ in range(100):
        if proc.poll() is not None:
            log.close()
            raise RuntimeError('Broker startup failed; see broker.log in the output directory.')
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.1):
                print('Local broker started; log available in the output directory.', flush=True)
                return proc, log
        except OSError:
            time.sleep(0.1)
    proc.terminate()
    log.close()
    raise RuntimeError('Broker did not start within 10 seconds; read broker.log')


def parse_args():
    parser = argparse.ArgumentParser(description='LoRaWAN E2/E3 priority and capacity sensitivity experiments.')
    parser.add_argument('--project', default=str(Path(__file__).resolve().parents[2]), help='Repository root containing the LoRaWAN model')
    parser.add_argument('--experiment', required=True, choices=['E2', 'E3'])
    parser.add_argument('--sizes', nargs='+', type=int, default=[100, 500, 1000])
    parser.add_argument('--seeds', nargs='+', type=int, default=[11, 22, 33, 44, 55])
    parser.add_argument('--fractions', nargs='+', type=float, default=[.1, .2, .3, .4, .5])
    parser.add_argument('--budgets', nargs='+', type=int, default=[32, 16, 8])
    parser.add_argument('--strategies', nargs='+', default=['nash', 'centralized'],
                        choices=['selfish', 'nash', 'consensus', 'centralized'])
    parser.add_argument('--port', type=int, default=18883)
    parser.add_argument('--output', default=None, help='Results directory; must not overlap reference source directories')
    return parser.parse_args()


def main():
    args = parse_args()
    project = Path(args.project).expanduser().resolve()
    external_home = Path(__file__).resolve().parent
    out = (Path(args.output).expanduser().resolve() if args.output else
           external_home / 'results' / args.experiment)
    if not (project / 'src' / 'lorawan_sma' / 'runtime.py').exists():
        raise FileNotFoundError('Invalid repository root: src/lorawan_sma/runtime.py not found.')
    protected = [project / part for part in ('src', 'knowledge', 'scripts', 'tests', 'baseline_archive', 'configs')]
    if out == project or any(out == d or d in out.parents for d in protected):
        raise ValueError('Output directory overlaps protected source or reference data.')
    if not (0 < min(args.fractions) <= max(args.fractions) <= 1):
        raise ValueError('Fractions must be strictly between 0 and 1.')
    if min(args.budgets) <= 0 or min(args.sizes) <= 0:
        raise ValueError('Budgets and populations must be positive integers.')
    out.mkdir(parents=True, exist_ok=True)

    fingerprint_before = original_fingerprint(project)
    sys.path.insert(0, str(project / 'src'))
    import numpy as np
    import mesa
    from lorawan_sma import runtime as original_runtime
    from lorawan_sma.agents import (EndDeviceAgent, Sensor, Actuator, GatewayAgent,
                                   ApplicationAgent, NetworkServerAgent)
    from lorawan_sma.knowledge import KnowledgeBase
    from lorawan_sma.messaging import MqttClient
    from lorawan_sma.radio import Config, Game
    from lorawan_sma.strategies import (SelfishUncoordinated, NashStrategy,
                                        DistributedConsensusStrategy, CentralizedOptimum)

    class ResearchRuntime(original_runtime.Runtime):
        """Configure device priorities before initializing the simulation agents.

        This preserves consistency between utility weights and application
        subscriptions while reusing the reference allocation algorithms.
        """
        def __init__(self, n, seed, outdir, config, critical_fraction, host='127.0.0.1', port=18883):
            self.root = project
            self.outdir = Path(outdir)
            self.outdir.mkdir(parents=True, exist_ok=True)
            self.rng = np.random.default_rng(seed)
            self.model = mesa.Model(rng=seed)
            self.n, self.seed, self.failure = n, seed, False
            self.kb = KnowledgeBase(self.root / 'knowledge' / 'lorawan.owl')
            telemetry_rule = self.kb.query('telemetry')
            alarm_rule = self.kb.query('alarm')
            # Apply the duty-cycle constraint defined in the knowledge base.
            config = replace(config, duty_cycle=telemetry_rule['duty_cycle'])
            weights = np.full(n, telemetry_rule['weight'])
            critical_count = int(n * critical_fraction)
            if critical_count:
                indices = self.rng.choice(n, size=critical_count, replace=False)
                weights[indices] = alarm_rule['weight']
            self.game = Game(config, weights, np.full(n, telemetry_rule['minimum_sf']))
            prefix = 'gap_experiment/' + uuid.uuid4().hex[:12]
            self.bus = MqttClient('runtime', prefix, host, port, self.outdir / 'mqtt.jsonl')
            self.prefix = prefix
            self.offline = threading.Event()
            self.bus.register(
                'sma/agent/1/statut',
                lambda t, m: self.offline.set() if m['value'] == 'offline' and m.get('kind') == 'lwt' else None
            )
            self.devices, self.actuators = [], []
            for i in range(n):
                app = 'alarm' if weights[i] > 1 else 'telemetry'
                self.devices.append(EndDeviceAgent(self.model, i, self.bus, self.game, self.kb, app))
                self.actuators.append(Actuator(i, self.bus))
            self.server = NetworkServerAgent(self.model, self.bus, self.game)
            self.server.allocation = [-1] * n
            self.apps = [ApplicationAgent(self.model, a, self.bus, self.game, self.kb)
                         for a in ('alarm', 'telemetry')]
            self.gw_buses, self.gateways = {}, {}
            self.active_gateways = list(range(config.gateways))
            for gw in self.active_gateways:
                bus = MqttClient(str(gw), prefix, host, port)
                self.gw_buses[gw] = bus
                self.gateways[gw] = GatewayAgent(self.model, gw, bus, self.game)
            for i in range(n):
                app = 'alarm' if weights[i] > 1 else 'telemetry'
                Sensor(i, app, self.bus).measure(float(i % 20))
            self.failure_record, self.trace = {}, []

    names = {'selfish': SelfishUncoordinated, 'nash': NashStrategy,
             'consensus': DistributedConsensusStrategy}
    fields = ['experiment', 'n', 'seed', 'critical_fraction', 'critical_count',
              'packet_budget', 'strategy', 'pdr', 'pdr_critical', 'pdr_telemetry',
              'admitted', 'utility_total', 'jain_pdr', 'energy_per_received_j',
              'rounds', 'equilibrium_verified', 'mqtt_published_main_client']
    records = []
    broker_process, broker_log = None, None
    error = None
    try:
        broker_process, broker_log = start_broker_if_needed(project, args.port, out)
        for n in args.sizes:
            for seed in args.seeds:
                grid = ([(fraction, 32) for fraction in args.fractions] if args.experiment == 'E2'
                        else [(0.2, budget) for budget in args.budgets])
                for fraction, budget in grid:
                    scope = f'n{n}_seed{seed}_critical{fraction:.2f}_budget{budget}'
                    # Isolate MILP cache entries by experimental configuration.
                    cache_dir = out / 'MILP_cache' / fingerprint_before[:12] / f'critical{fraction:.2f}_budget{budget}'
                    for strategy_name in args.strategies:
                        run_dir = out / 'raw' / scope / strategy_name
                        if (run_dir / 'run.json').exists():
                            print('Existing result found; verifying metadata:', run_dir, flush=True)
                            data = json.loads((run_dir / 'run.json').read_text(encoding='utf-8'))
                            meta = data.get('external_experiment', {})
                            if (meta.get('project_hash') != fingerprint_before or
                                meta.get('critical_fraction') != fraction or
                                meta.get('packet_budget') != budget):
                                raise RuntimeError('Cached result metadata differs from experiment configuration: ' + str(run_dir))
                        else:
                            rt = ResearchRuntime(n, seed, run_dir, Config(packet_budget=budget),
                                                 critical_fraction=fraction, port=args.port)
                            strategy = (CentralizedOptimum(cache_dir) if strategy_name == 'centralized'
                                        else names[strategy_name]())
                            data = rt.execute(strategy, strategy_name)
                            data['external_experiment'] = {
                                'name': args.experiment,
                                'critical_fraction': fraction,
                                'packet_budget': budget,
                                'critical_count': int(n * fraction),
                                'project_hash': fingerprint_before,
                                'executed_without_source_edits': True,
                            }
                            (run_dir / 'run.json').write_text(json.dumps(data, indent=2), encoding='utf-8')
                        m = data['metrics']
                        row = dict(experiment=args.experiment, n=n, seed=seed,
                                   critical_fraction=fraction, critical_count=int(n * fraction),
                                   packet_budget=budget, strategy=strategy_name, pdr=m['pdr'],
                                   pdr_critical=m['pdr_critical'], pdr_telemetry=m['pdr_telemetry'],
                                   admitted=m['active'], utility_total=m['utility_total'],
                                   jain_pdr=m['jain_pdr'], energy_per_received_j=m['energy_per_received_j'],
                                   rounds=data['rounds'], equilibrium_verified=data.get('equilibrium_verified'),
                                   mqtt_published_main_client=data['mqtt_published'])
                        records.append(row)
                        print(f"{args.experiment} {scope} {strategy_name} | admitted={m['active']} "
                              f"PDR={m['pdr']:.3f} W={m['utility_total']:.2f}", flush=True)
                        with (out / 'results.csv').open('w', newline='', encoding='utf-8') as csv_file:
                            writer = csv.DictWriter(csv_file, fieldnames=fields)
                            writer.writeheader()
                            writer.writerows(records)
    except Exception as exc:
        error = repr(exc)
        raise
    finally:
        if broker_process is not None:
            broker_process.terminate()
            try:
                broker_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                broker_process.kill()
                broker_process.wait()
        if broker_log is not None:
            broker_log.close()
        fingerprint_after = original_fingerprint(project)
        manifest = dict(experiment=args.experiment, original_project=str(project),
                        original_hash_before=fingerprint_before, original_hash_after=fingerprint_after,
                        original_unchanged=(fingerprint_before == fingerprint_after),
                        runs_completed=len(records), error=error,
                        limitations='Analytical radio; existing Nash/MILP algorithms; actual MQTT; no E6 claim.',
                        params=vars(args))
        (out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        if fingerprint_before != fingerprint_after:
            raise RuntimeError('Reference source fingerprint changed during experiment execution.')
        print('Reference source fingerprint verified:', fingerprint_after[:16], flush=True)


if __name__ == '__main__':
    main()
