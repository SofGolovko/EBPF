
# Матрица экспериментальных сценариев eBPF

## Общие параметры

- ОС: Ubuntu 24.04
- Kernel: 6.8.0-155-generic
- Kubernetes: Minikube
- Namespace: ebpf-tests

## Установленные инструменты

- Falco 0.45.2
- Tracee 0.24.1
- Tetragon (версию уточнить)

## Сценарии

| ID | Сценарий | Положительный тест | Отрицательный тест |
|---|---|---|---|
| T01 | Bash execution | /usr/bin/bash | /bin/sh |
| T02 | Fileless execution | memfd execution | Disk execution |
| T03 | Docker socket access | docker.sock | benign.sock |

## Метрики

- TP — истинно положительное обнаружение
- FP — ложноположительное обнаружение
- TN — истинно отрицательное обнаружение
- FN — ложноотрицательное обнаружение
- Precision
- Recall
- F1-score
- Detection latency
- CPU utilization
- RAM utilization

## Методика

- 10 предварительных запусков для проверки сценариев.
- 30 измерительных повторений каждого сценария.
- Одинаковые тестовые условия для всех инструментов.
- Сохранение исходных событий в JSON.
- Отдельная регистрация времени запуска и обнаружения.
