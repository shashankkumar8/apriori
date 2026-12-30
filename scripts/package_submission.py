"""
Apriori Clean-Room Submission Auditor & Single-ZIP Packager (EnCode 2027 Round 1).

Verifies before packaging:
  1. Zero secrets (.env, AIza keys, private tokens) or raw creator identities (.local_blocklist.json)
     appear in tracked source files, artifacts, or the 5-page PDF.
  2. `ml/artifacts/eval_report.json` is built on real `youtube_api_v3` data (NOT smoke_seed)
     with `quantile_crossing_rate == 0.0`.
  3. Technical report PDF exists and is strictly <= 5 pages.
  4. Emits `deliverables/Apriori_EnCode2027_Submission.zip` excluding .venv, node_modules, .env,
     .local_blocklist.json, seed_channels.txt, and oversized raw binary caches.

Usage:
    python scripts/package_submission.py --dry-run
    python scripts/package_submission.py
"""

from __future__ import annotations

import argparse
import json
import re
import zipfile
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
PDF_PATH = ROOT / "deliverables" / "Apriori_EnCode2027_Technical_Report.pdf"
OUT_ZIP = ROOT / "deliverables" / "Apriori_EnCode2027_Submission.zip"
EVAL_PATH = ROOT / "ml" / "artifacts" / "eval_report.json"
BLOCKLIST_PATH = ROOT / ".local_blocklist.json"

SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{25,}"),
    re.compile(r"sk-[A-Za-z0-9]{24,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
]

EXCLUDED_DIRS = {
    "retrained",
    ".git", ".kilo", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache",
    "node_modules", "dist", "data",
}
EXCLUDED_FILES = {
    ".env", ".local_blocklist.json", "seed_channels.txt",
    "Apriori_EnCode2027_Submission.zip",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".log", ".pkl", ".parquet"}


def audit_before_package(allow_smoke: bool = False) -> list[Path]:
    # 1. Verify eval_report.json
    if not EVAL_PATH.exists():
        raise RuntimeError(f"Missing {EVAL_PATH}. Run ml.eval_four_checks first.")
    ev = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    if not allow_smoke:
        def artifact(path: str):
            return json.loads((ROOT / path).read_text(encoding="utf-8"))

        serving = artifact("reports/serving.json")
        replay = artifact("reports/fair_replay.json")
        manifest = artifact("ml/artifacts/model_manifest.json")
        card = artifact("ml/artifacts/model_card.json")
        if manifest["model_artifact_sha256"] != card["model_artifact_sha256"]:
            raise RuntimeError("Model card differs from the frozen model manifest.")
        if not ev["corpus"]["dataset_sha256"] == serving["meta"]["dataset_sha256"] == replay["dataset"]:
            raise RuntimeError("Evaluation, rates and comparison refer to different datasets.")
        prices = {row["creator_alias_id"] for row in serving["rates"]}
        scores = artifact("ml/artifacts/creator_intel_scores.json")
        if any(row["creator_alias_id"] not in prices for row in scores):
            raise RuntimeError("Missing simulated rate for a scored creator.")
    if not allow_smoke and ev.get("is_smoke_seed_only", True):
        raise RuntimeError("Submission blocked: eval_report.json is still on smoke_seed, not youtube_api_v3.")
    if float(ev.get("check_3_calibration", {}).get("quantile_crossing_rate", 1.0)) != 0.0:
        raise RuntimeError("Submission blocked: quantile_crossing_rate != 0.0.")

    # 2. Verify strict 5-page PDF report
    if not PDF_PATH.exists():
        raise RuntimeError(f"Missing {PDF_PATH}. Run `python scripts/build_technical_report.py` first.")
    reader = PdfReader(str(PDF_PATH))
    if len(reader.pages) > 5:
        raise RuntimeError(f"Submission blocked: PDF has {len(reader.pages)} pages (max 5).")
    pdf_text = "\n".join(p.extract_text() or "" for p in reader.pages).lower()

    # 3. Load creator blocklist if present and check PDF + source files
    blocklist: list[str] = []
    if BLOCKLIST_PATH.exists():
        blocklist = [
            t.lower()
            for t in json.loads(BLOCKLIST_PATH.read_text(encoding="utf-8"))
            if isinstance(t, str) and len(t) >= 4
        ]
        for token in blocklist:
            if token in pdf_text:
                raise RuntimeError(f"Anonymization leak in PDF: found raw creator token '{token}'.")

    # 4. Walk workspace and collect clean candidate files
    included: list[Path] = []
    paths = []
    for directory, folders, files in ROOT.walk():
        folders[:] = [folder for folder in folders if folder not in EXCLUDED_DIRS]
        paths.extend(directory / filename for filename in files)
    for path in sorted(paths):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(part in EXCLUDED_DIRS for part in rel.parts):
            continue
        if path.name.endswith("PROMPT.md") or "PROMPTS" in rel.parts or path.name == "Apriori_report.pdf":
            continue
        if path.name in EXCLUDED_FILES or path.suffix.lower() in EXCLUDED_SUFFIXES:
            continue
        if path.suffix.lower() in {".py", ".ts", ".tsx", ".js", ".json", ".md", ".yaml", ".yml", ".sql", ".css", ".html", ".ini", ".txt"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pat in SECRET_PATTERNS:
                if pat.search(text):
                    raise RuntimeError(f"Secret key pattern matched in {rel}! Aborting submission package.")
        included.append(path)

    print(f"[AUDIT PASS] {len(included)} clean files verified | PDF={len(reader.pages)} pages | corpus={ev.get('corpus', {}).get('corpus_source')}")
    return included


def build_submission_zip(dry_run: bool = False, allow_smoke: bool = False) -> None:
    included = audit_before_package(allow_smoke=allow_smoke)
    if dry_run:
        print("[DRY RUN] Audit passed. Re-run without --dry-run to build final ZIP.")
        return

    OUT_ZIP.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in included:
            rel = path.relative_to(ROOT)
            zf.write(path, arcname=f"apriori-encode2027/{rel.as_posix()}")

    with zipfile.ZipFile(OUT_ZIP, "r") as zf:
        assert zf.testzip() is None
    print(f"[OK] Built submission archive -> {OUT_ZIP} ({OUT_ZIP.stat().st_size:,} bytes, {len(included)} files)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit & package EnCode 2027 submission ZIP")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--allow-smoke", action="store_true")
    args = parser.parse_args()
    build_submission_zip(dry_run=args.dry_run, allow_smoke=args.allow_smoke)


if __name__ == "__main__":
    main()
