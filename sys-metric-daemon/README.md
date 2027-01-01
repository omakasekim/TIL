# sys-metric-daemon

Zero-dependency system metrics exporter in Prometheus text exposition format.

## Overview

Monitoring host systems often involves heavy agent daemons. `sys-metric-daemon` is a minimal, pure-standard-library metric collector that gathers CPU load averages and the space of the root file system, formatting them in Prometheus text exposition format. It prints one sample, or serves `/metrics` over HTTP.

## Features

- Prometheus Format: With `--port`, directly consumable by Prometheus scrapers, VictoriaMetrics, or Telegraf.
- Metric Collection: Gathers 1-minute, 5-minute, and 15-minute load averages alongside total, used, and free disk bytes.
- Streaming Statistics: A smoothed 1-minute load (EWMA, weight 0.3 on the newest sample), its sample variance, and a Page-Hinkley flag that is 1 while the load is well above its running mean.
- Standard Library Implementation: Uses `os.getloadavg()` and `shutil.disk_usage()`, eliminating C-extension prerequisites. Runs on Linux and macOS; Windows has no load average.

## Installation

```bash
git clone https://gitlab.com/jk9576/sys-metric-daemon.git
cd sys-metric-daemon
pip install -e .
```

## CLI Usage

```bash
sys-metrics
```

Sample Output:

```
# TYPE node_disk_bytes_total gauge
node_disk_bytes_total 494384128000.0000
# TYPE node_disk_bytes_used gauge
node_disk_bytes_used 284120934400.0000
# TYPE node_disk_bytes_free gauge
node_disk_bytes_free 210263193600.0000
# TYPE node_disk_utilization_ratio gauge
node_disk_utilization_ratio 0.5747
# TYPE node_load1 gauge
node_load1 1.8200
# TYPE node_load5 gauge
node_load5 1.9500
# TYPE node_load15 gauge
node_load15 2.1000
# TYPE node_load1_ewma gauge
node_load1_ewma 1.8200
# TYPE node_load1_variance gauge
node_load1_variance 0.0000
# TYPE node_load_anomaly_flag gauge
node_load_anomaly_flag 0.0000
```

The last three need more than one sample, so they say nothing new in a single run. To let Prometheus collect them over time, run a server:

```bash
sys-metrics --port 9101
curl http://127.0.0.1:9101/metrics
```

Each request to `/metrics` takes one sample. The server listens on `127.0.0.1` unless `--host` gives another address, has no access control, and stops on Ctrl+C. `--port 0` picks a free port and prints it. A port in use prints `error: ...` and exits with status 2.

The flag adds up how far each load lies above the running mean, less 0.1, and turns to 1 when the sum has risen by more than 5. That suits a machine with a few processors; on one with many, ordinary changes in load are larger and set it often.

## Python API Usage

```python
from sys_metrics.collector import MetricCollector

collector = MetricCollector()
metrics = collector.get_disk_metrics("/")
print(f"Disk Free: {metrics['node_disk_bytes_free'] / (1024**3):.2f} GiB")
```

## Running Tests

```bash
python -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
