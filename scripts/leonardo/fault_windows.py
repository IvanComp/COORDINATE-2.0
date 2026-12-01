import csv
import hashlib
import io
import json
import os
import sys
from bisect import bisect_right
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from sim.simulator import run_with_stats
from sim.contextual_bandit import POLICY_VERSION
from run_one_rep import validate_affinity
DAY = 86400
HOUR = 3600
DAYS = 90
SEEDS = tuple(range(40001,40011))
ARCHITECTURES = {'DA':'dynamic-adaptation', 'CE':'centralized-impprox', 'SD':'semi-decentralized', 'FD':'decentralized'}
PROFILES = {
    'reference': (16, .18, .55),
    'short': (8, .18, .55),
    'long': (24, .18, .55),
    'mild': (16, .12, .30),
    'severe': (16, .24, .80),
}
DEADLINE = 1800
REFERENCE = json.loads(Path(__file__).with_name("fault_reference.json").read_text())
EXCLUDED = {'total_overhead_ms', 'rtlola_query_ms', 'scoring_ms'}

def get_phases(profile, days):
    duration, failure, loss = PROFILES[profile]
    phases = []
    for hour in range(days*24):
        workload_interference = hour % 40 >= 24
        fault_active = hour >= 24 and (hour - 24) % 40 < duration
        load = 120 if workload_interference else 30
        mean_interval = load if hour % 24 < 12 else load * 1.1
        label = 'fault' if fault_active else 'outside_fault'
        phase = dict(label=label, start=hour*HOUR, end=(hour+1)*HOUR,
                     FAIL_PROB=failure if fault_active else .06,
                     COMM_FAIL_PROB=loss if fault_active else .01,
                     N_MALICIOUS=0 if workload_interference else 8,
                     COORDINATOR_AVAILABLE=True, COORDINATOR_SERVICE_TIME=.25,
                     ITEM_SPAWNING_TIME=mean_interval)
        if phases and all(phases[-1][k] == v for k,v in phase.items() if k not in ('start','end')):
            phases[-1]['end'] = phase['end']
        else:
            phases.append(phase)
    return phases

def arrival_hash(path):
    key = hashlib.sha256()
    with path.open('rb') as f:
        for line in f:
            if line.rstrip().endswith(b',create'):
                key.update(line)
    return key.hexdigest()

def overhead_data(path, horizon, policy_version):
    with path.open(newline='') as f:
        rows = list(csv.DictReader(f))
    assert rows and {r['service_window_s'] for r in rows} == {'1800.0'}
    assert {r['monitor_window_s'] for r in rows} == {'3600.0'}
    assert {r['bandit_policy_version'] for r in rows} == {policy_version}
    assert all(float(r['sim_time']) <= horizon for r in rows)
    for row in rows:
        if row['switched'] != 'True':
            continue
        if row['switch_reason'] == 'network_recovered_return_to_sd':
            assert row['selected_architecture'] == 'semi-decentralized'
            assert row['current_architecture'] != row['selected_architecture']
        else:
            assert row['service_state'] == 'degraded'
            assert int(row['service_degraded_checks']) >= int(row['service_required_checks'])
    count = sum(r['latency_source'].startswith('rtlola:') for r in rows)
    assert count>0
    digest=hashlib.sha256()
    for row in rows:
        digest.update(json.dumps({k:v for k,v in row.items() if k not in EXCLUDED},sort_keys=True).encode())
    path.unlink()
    return len(rows),count,digest.hexdigest()

def write_csv(path, rows):
    with path.open('w', newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def run(job):
    profile,seed,arm,days,output,binary=job
    folder=output/profile/str(seed)/arm
    folder.mkdir(parents=True, exist_ok=True)
    raw = Path(os.environ.get('COORDINATE_LOCAL_OUTPUT', folder)) / profile / arm
    raw.mkdir(parents=True, exist_ok=True)
    cfg=dict(REFERENCE)
    cfg.update(SIM_TIME=days*DAY, RANDOM_SEED=seed,ARCHITECTURE=ARCHITECTURES[arm],
               PHASES=get_phases(profile,days), LOGFILE=str(raw/'events.csv'),
               SIMTIME_LOGFILE=str(raw/'timing.csv'), RESULTS_DIR=str(raw), LOG_ITEM=True, RTLOLA_BINARY_PATH=binary)
    for field in ('FAIL','RECOVERY','DELIVERY','EXPIRE'):
        cfg[f'LOG_{field}']=False
    config=folder/'config.json'
    saved_result=folder/'result.json'
    saved_phase=folder/'by_phase.json'
    if saved_result.exists() and saved_phase.exists():
        previous = json.loads(config.read_text())
        mutable = {"LOGFILE", "SIMTIME_LOGFILE", "RESULTS_DIR"}
        assert {k: v for k, v in previous.items() if k not in mutable} == {
            k: v for k, v in cfg.items() if k not in mutable
        }, config
        return json.loads(saved_result.read_text())
    config.write_text(json.dumps(cfg))
    with redirect_stdout(io.StringIO()):
        result=run_with_stats(str(config),collect_tasks=True)
    source=raw/'events.csv'
    digest=arrival_hash(source)
    with source.open('rb') as stream:
        event_digest=hashlib.file_digest(stream,'sha256').hexdigest()
    source.unlink()
    m=result.metrics
    assert m['created']==len(result.tasks)
    assert m['delivered']==sum(t.outcome=='deliver' for t in result.tasks.values())
    assert m['last_sim_time']<=cfg['SIM_TIME']
    phases=cfg['PHASES']
    starts=[p['start'] for p in phases]
    cohorts=defaultdict(Counter)
    for item in result.tasks.values():
        phase=phases[bisect_right(starts,item.created_at)-1]['label']
        c=cohorts[phase]
        c['created']+=1
        if item.outcome=='deliver':
            latency=item.ended_at-item.created_at
            c['delivered']+=1
            c['relative_latency_sum_s']+=max(0,latency-item.minimum_delivery_time)
        if item.created_at>cfg['SIM_TIME']-DEADLINE:
            continue
        c['complete_followup']+=1
        if item.outcome=='deliver':
            assert 0<=latency<=DEADLINE
            c['delivered_within_5min']+=latency<=300
            c['delivered_within_10min']+=latency<=600
            c['elapsed_until_delivery_or_deadline_sum_s']+=latency
        else:
            c['elapsed_until_delivery_or_deadline_sum_s']+=DEADLINE
    all_cohorts=Counter()
    for counts in cohorts.values(): all_cohorts.update(counts)
    if arm=='DA':
        monitor,rtlola,digest_policy=overhead_data(
            raw/'events_overhead.csv', cfg['SIM_TIME'], cfg.get('BANDIT_RECOVERY_POLICY', POLICY_VERSION)
        )
    else:
        monitor,rtlola,digest_policy=0,0,''
    row=dict(profile=profile,rep=SEEDS.index(seed)+1,seed=seed,coord_label=arm,arm=arm,status="ok",days=days,created=m['created'],delivered=m['delivered'],
             complete_followup=all_cohorts['complete_followup'],
             delivery_pct=100*m['delivered']/m['created'],
             relative_latency_s=m['avg_relative_latency_s'],
             within_5min_pct=100*all_cohorts['delivered_within_5min']/all_cohorts['complete_followup'],
             within_10min_pct=100*all_cohorts['delivered_within_10min']/all_cohorts['complete_followup'],
             elapsed_until_delivery_or_deadline_s=all_cohorts['elapsed_until_delivery_or_deadline_sum_s']/all_cohorts['complete_followup'],
             switches=m['switch_count'],adapt_checks=monitor,rtlola_latency_checks=rtlola,
             workload_sha256=digest,event_sha256=event_digest,decision_sha256=digest_policy)
    fields=('created','delivered','relative_latency_sum_s','complete_followup','delivered_within_5min',
            'delivered_within_10min','elapsed_until_delivery_or_deadline_sum_s')
    by_phase=[dict(profile=profile,seed=seed,arm=arm,phase=phase,**{k:counts[k] for k in fields})
              for phase,counts in cohorts.items()]
    (folder/'by_phase.json').write_text(json.dumps(by_phase))
    temp = folder / "result.tmp"
    temp.write_text(json.dumps(row))
    temp.replace(folder / "result.json")
    return row

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("rep", type=int, choices=range(1, 11))
    parser.add_argument("--profile", required=True, choices=PROFILES)
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    seed = SEEDS[args.rep - 1]
    binary = os.environ["RTLOLA_BINARY_PATH"]
    if not args.local:
        validate_affinity()
    jobs = [(args.profile, seed, arm, 1 if args.test else DAYS, args.output, binary)
            for arm in ARCHITECTURES]
    rows = [run(job) for job in jobs]
    if len({r["workload_sha256"] for r in rows}) != 1:
        raise RuntimeError(f"Unmatched workload for seed {seed}")
    phases = [phase for p, s, a, _, out, _ in jobs
              for phase in json.loads((out / p / str(s) / a / "by_phase.json").read_text())]
    write_csv(args.output / "runs.csv", rows)
    write_csv(args.output / "by_phase.csv", phases)


if __name__ == "__main__":
    main()
