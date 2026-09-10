"""Generic website technology detector — CLI over the app's detector.

Reuses the SAME engine as the in-app "Analizar empresas" feature
(HttpTechDetector + AnalyzeCompanies), so CLI and UI never drift.
**Genesys is just the example** — edit the catalog in
app/infrastructure/tech_detection/signatures.py to detect ANY technology.

LIMITATION: sees the PRESENT only. `detected_at` is when WE detected the
tech, not when the company adopted it (that needs BuiltWith / Wappalyzer).

Usage (run from the backend/ folder):
    python scripts/tech_detector.py acme.com otra-empresa.com
    python scripts/tech_detector.py --csv salida.csv acme.com
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

# Make the app package importable when run as a plain script.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.application.use_cases.tech_detection import AnalyzeCompanies  # noqa: E402
from app.infrastructure.tech_detection.http_detector import HttpTechDetector  # noqa: E402


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Detecta tecnologías (ej. Genesys) en webs.")
    ap.add_argument("domains", nargs="+", help="dominios a analizar (ej. acme.com)")
    ap.add_argument("--csv", help="guarda el resultado en este CSV")
    args = ap.parse_args(argv)

    results = AnalyzeCompanies(HttpTechDetector()).execute(args.domains)
    for r in results:
        print(f"- {r.domain:28} | {r.verdict:48} | {', '.join(r.technologies)}")
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["domain", "detected_at", "category", "technologies", "verdict", "error"])
            for r in results:
                w.writerow([
                    r.domain, r.detected_at.isoformat(), r.category,
                    ", ".join(r.technologies), r.verdict, r.error or "",
                ])
        print(f"\nCSV guardado en {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
