
import csv
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean

RAW_FILE = Path("experiments/results/baseline-raw.prom")
RESULTS_DIR = Path("experiments/results")

MIB = 1024 ** 2

TOOLS = {
    "Falco": [("falco", "falco")],
    "Tracee": [("tracee", "tracee")],
    "Tetragon": [
        ("kube-system", "tetragon"),
        ("kube-system", "export-stdout"),
    ],
}

METRIC_RE = re.compile(
    r'^(container_cpu_usage_seconds_total|'
    r'container_memory_working_set_bytes)'
    r'\{([^}]*)\}\s+([0-9.eE+-]+)(?:\s+(\d+))?$'
)

LABEL_RE = re.compile(r'(\w+)="((?:\\.|[^"])*)"')
SAMPLE_RE = re.compile(r'^# SAMPLE\s+(\d+)\s+(.+)$')


def main():
    if not RAW_FILE.is_file():
        raise FileNotFoundError(RAW_FILE)

    samples = {}
    sample_times = {}
    current_sample = None

    # Читаем исходные метрики
    for line in RAW_FILE.read_text(encoding="utf-8").splitlines():

        sm = SAMPLE_RE.match(line)

        if sm:
            current_sample = int(sm.group(1))
            sample_times[current_sample] = (
                datetime.fromisoformat(sm.group(2)).timestamp()
            )
            samples.setdefault(current_sample, {})
            continue

        if current_sample is None:
            continue

        m = METRIC_RE.match(line)

        if not m:
            continue

        metric, labels_raw, value_raw, timestamp_raw = m.groups()

        labels = dict(LABEL_RE.findall(labels_raw))

        namespace = labels.get("namespace", "")
        pod = labels.get("pod", "")
        container = labels.get("container", "")

        if not namespace or not pod or not container:
            continue

        key = (namespace, pod, container)

        entry = samples[current_sample].setdefault(key, {})

        value = float(value_raw)

        if metric == "container_cpu_usage_seconds_total":
            entry["cpu"] = value
            entry["cpu_ts"] = (
                float(timestamp_raw) / 1000
                if timestamp_raw
                else sample_times[current_sample]
            )

        elif metric == "container_memory_working_set_bytes":
            entry["memory"] = value

    print("Samples loaded:", len(samples))

    # Рассчитываем CPU по разнице накопительных счётчиков
    previous = {}
    cpu_rates = defaultdict(dict)

    for sample in sorted(samples):

        for key, data in samples[sample].items():

            if "cpu" not in data:
                continue

            cpu = data["cpu"]
            timestamp = data["cpu_ts"]

            if key in previous:

                old_cpu, old_timestamp = previous[key]

                dt = timestamp - old_timestamp
                delta = cpu - old_cpu

                if dt > 0 and delta >= 0:
                    cpu_rates[sample][key] = delta / dt * 1000

            previous[key] = (cpu, timestamp)

    # Формируем временные ряды для инструментов
    series = []

    for sample in sorted(samples):

        for tool, components in TOOLS.items():

            keys = [
                key for key in samples[sample]
                if any(
                    key[0] == namespace and key[2] == container
                    for namespace, container in components
                )
            ]

            cpu_values = [
                cpu_rates[sample][key]
                for key in keys
                if key in cpu_rates[sample]
            ]

            memory_values = [
                samples[sample][key]["memory"]
                for key in keys
                if "memory" in samples[sample][key]
            ]

            series.append({
                "sample": sample,
                "tool": tool,
                "cpu_mcores": (
                    sum(cpu_values) if cpu_values else None
                ),
                "memory_mib": (
                    sum(memory_values) / MIB
                    if memory_values else None
                ),
                "cpu_components": len(cpu_values),
                "memory_components": len(memory_values),
            })

    # Итоговая статистика
    summary = []

    print("\n===== RESOURCE SUMMARY =====")
    print(
        f"{'Tool':<12} {'CPU AVG':>12} {'CPU MAX':>12} "
        f"{'RAM AVG':>12} {'RAM MAX':>12}"
    )

    for tool in TOOLS:

        rows = [r for r in series if r["tool"] == tool]

        cpu = [
            r["cpu_mcores"] for r in rows
            if r["cpu_mcores"] is not None
        ]

        memory = [
            r["memory_mib"] for r in rows
            if r["memory_mib"] is not None
        ]

        result = {
            "tool": tool,
            "cpu_avg_mcores": mean(cpu) if cpu else None,
            "cpu_peak_mcores": max(cpu) if cpu else None,
            "memory_avg_mib": mean(memory) if memory else None,
            "memory_peak_mib": max(memory) if memory else None,
            "cpu_intervals": len(cpu),
            "memory_samples": len(memory),
        }

        summary.append(result)

        print(
            f"{tool:<12} "
            f"{result['cpu_avg_mcores'] or 0:>11.2f} "
            f"{result['cpu_peak_mcores'] or 0:>11.2f} "
            f"{result['memory_avg_mib'] or 0:>11.2f} "
            f"{result['memory_peak_mib'] or 0:>11.2f}"
        )

    # Детализация по контейнерам
    print("\n===== CONTAINER BREAKDOWN =====")

    all_keys = sorted({
        key
        for sample_data in samples.values()
        for key in sample_data
        if any(
            key[0] == namespace and key[2] == container
            for components in TOOLS.values()
            for namespace, container in components
        )
    })

    for key in all_keys:

        cpu = [
            cpu_rates[s][key]
            for s in cpu_rates
            if key in cpu_rates[s]
        ]

        memory = [
            samples[s][key]["memory"] / MIB
            for s in samples
            if key in samples[s] and "memory" in samples[s][key]
        ]

        print(
            f"{key[0]}/{key[2]}: "
            f"CPU AVG={mean(cpu) if cpu else 0:.2f} mcores, "
            f"CPU MAX={max(cpu) if cpu else 0:.2f} mcores, "
            f"RAM AVG={mean(memory) if memory else 0:.2f} MiB"
        )

    # Сохраняем результаты
    with (RESULTS_DIR / "resource-summary.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(
            f, fieldnames=list(summary[0].keys())
        )
        writer.writeheader()
        writer.writerows(summary)

    with (RESULTS_DIR / "resource-timeseries.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(
            f, fieldnames=list(series[0].keys())
        )
        writer.writeheader()
        writer.writerows(series)

    print("\n===== COMPLETE =====")
    print("Summary: experiments/results/resource-summary.csv")
    print("Time series: experiments/results/resource-timeseries.csv")


if __name__ == "__main__":
    main()
