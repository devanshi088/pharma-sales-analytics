"""Run every stage in order. Stops at the first failure.

    python run_all.py              # full pipeline
    python run_all.py --from forecast   # start from a later stage
"""
import argparse
import subprocess
import sys
import time

STAGES = [
    ("generate", "src/generate_data.py"),
    ("load", "src/load_to_sql.py"),
    ("forecast", "src/forecast.py"),
    ("analysis", "src/analysis.py"),
    ("report", "src/monthly_report.py"),
]

ap = argparse.ArgumentParser()
ap.add_argument("--from", dest="start", choices=[s for s, _ in STAGES], default="generate")
args = ap.parse_args()
names = [s for s, _ in STAGES]

for name, script in STAGES[names.index(args.start):]:
    print(f"\n=== {name}: {script}")
    t = time.time()
    result = subprocess.run([sys.executable, script])
    if result.returncode != 0:
        sys.exit(f"stage '{name}' failed (exit {result.returncode})")
    print(f"--- {name} done in {time.time() - t:.1f}s")
print("\nall stages complete")
