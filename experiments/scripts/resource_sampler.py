
import csv
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

NODE = "ebpf-security"
SAMPLES = 13
INTERVAL = 15

BASE_DIR = Path("experiments/results")
CSV_FILE = BASE_DIR / "baseline-resource.csv"
RAW_FILE = BASE_DIR / "baseline-raw.prom"

METRIC_URL = (
    f"/api/v1/nodes/{NODE}/proxy/metrics/resource"
)

METRIC_RE = re.compile(
    r'^(container_cpu_usage_seconds_total|'
    r'container_memory_working_set_bytes|'
    r'node_cpu_usage_seconds_total|'
    r'node_memory_working_set_bytes)'
    r'(?:\{([^}]*)\})?\s+'
    r'([0-9.eE+-]+)(?:\s+(\d+))?$'
)

LABEL_RE = re.compile(r'(\w+)="((?:\\.|[^"])*)"')


def parse_metrics(raw, scrape_time):
    result = {}

    for line in raw.splitlines():
        match = METRIC_RE.match(line)

        if not match:
            continue

        metric, labels_raw, value_raw, timestamp_raw = match.groups()

        labels = dict(
            LABEL_RE.findall(labels_raw or "")
        )

        value = float(value_raw)

        timestamp = (
            float(timestamp_raw) / 1000
            if timestamp_raw
            else scrape_time
        )

        if metric.startswith("node_"):
            key = ("node", "", "", "")
        else:
            key = (
                "container",
                labels.get("namespace", ""),
                labels.get("pod", ""),
                labels.get("container", "")
            )

        entry = result.setdefault(
            key,
            {"cpu": None, "memory": None, "cpu_ts": None}
        )

        if metric.endswith("cpu_usage_seconds_total"):
            entry["cpu"] = value
            entry["cpu_ts"] = timestamp

        elif metric.endswith("memory_working_set_bytes"):
            entry["memory"] = value

    return result


def main():
    BASE_DIR.mkdir(parents=True, exist_ok=True)

    previous_cpu = {}
    rows = []

    with RAW_FILE.open("w", encoding="utf-8") as raw_file:

        next_tick = time.monotonic()

        for sample in range(1, SAMPLES + 1):
            print(f"\n===== SAMPLE {sample}/{SAMPLES} =====")

            command = [
            "/usr/local/bin/minikube",
            "-p", "ebpf-security",
            "kubectl", "--",
            "--request-timeout=20s",
            "get",
            "--raw",
            METRIC_URL
            ]
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=True
            )

            scrape_time = time.time()

            raw_file.write(
                f"\n# SAMPLE {sample} "
                f"{datetime.now(timezone.utc).isoformat()}\n"
            )
            raw_file.write(result.stdout)
            raw_file.flush()

            metrics = parse_metrics(
                result.stdout,
                scrape_time
            )

            for key, data in metrics.items():
                scope, namespace, pod, container = key

                cpu = data["cpu"]
                memory = data["memory"]
                cpu_ts = data["cpu_ts"]

                cpu_mcores = None

                if cpu is not None:
                    if key in previous_cpu:
                        old_cpu, old_ts = previous_cpu[key]

                        delta_time = cpu_ts - old_ts
                        delta_cpu = cpu - old_cpu

                        if delta_time > 0 and delta_cpu >= 0:
                            cpu_mcores = (
                                delta_cpu / delta_time * 1000
                            )

                    previous_cpu[key] = (cpu, cpu_ts)

                row = {
                    "sample": sample,
                    "timestamp": datetime.now(
                        timezone.utc
                    ).isoformat(),
                    "scope": scope,
                    "namespace": namespace,
                    "pod": pod,
                    "container": container,
                    "cpu_total_core_seconds": cpu,
                    "cpu_mcores": cpu_mcores,
                    "memory_mib": (
                        memory / (1024 ** 2)
                        if memory is not None
                        else None
                    )
                }

                rows.append(row)

            print(f"Collected metrics: {len(metrics)}")

            next_tick += INTERVAL

            delay = next_tick - time.monotonic()

            if delay > 0 and sample < SAMPLES:
                time.sleep(delay)

    if rows:
        with CSV_FILE.open(
            "w",
            newline="",
            encoding="utf-8"
        ) as file:
            writer = csv.DictWriter(
                file,
                fieldnames=list(rows[0].keys())
            )

            writer.writeheader()
            writer.writerows(rows)

    print("\n===== COLLECTION COMPLETE =====")
    print(f"CSV: {CSV_FILE}")
    print(f"Raw metrics: {RAW_FILE}")
    print(f"Samples: {SAMPLES}")
    print(f"Interval: {INTERVAL} seconds")


if __name__ == "__main__":
    main()
