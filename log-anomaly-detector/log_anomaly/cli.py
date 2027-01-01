import argparse
import sys
from .detector import LogAnomalyDetector

def main(argv=None):
    parser = argparse.ArgumentParser(prog="log-anomaly")
    parser.add_argument("counts", nargs="+", type=int, help="Event counts per sliding time bucket")
    parser.add_argument("--threshold", type=float, default=2.5, help="Flag windows with |z| at or above this (default: 2.5)")
    parser.add_argument("--window", type=int, default=30, help="Earlier windows used as the baseline (default: 30)")
    args = parser.parse_args(argv)
    try:
        detector = LogAnomalyDetector(z_threshold=args.threshold, window=args.window)
    except ValueError as exc:
        parser.error(str(exc))
    for w in detector.evaluate_counts(args.counts):
        mark = " [!] ANOMALY" if w.is_anomaly else ""
        z = "n/a" if w.z_score is None else f"{w.z_score:.2f}"
        print(f"Window {w.window_index:<4} Count: {w.event_count:<6} Z-Score: {z:>6}{mark}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
