"""Batch AMRFinderPlus runner for WSL2 Ubuntu / Linux with DB update, QC, resume & error logging.

Usage:
  python -m app.run_amrfinder_batch \
    --fasta-dir data/genomes \
    --out-dir data/amrfinder_tsvs \
    --update-db \
    --skip-existing
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from .genomics import (
    amrfinder_available,
    build_amrfinder_db_args,
    get_amrfinder_version,
    parse_amrfinder_tsv,
    run_amrfinder_update,
    validate_fasta_bytes,
)

FASTA_EXTENSIONS = (".fasta", ".fa", ".fna", ".fas")


def process_directory(
    fasta_dir: Path,
    out_dir: Path,
    organism: str = "Neisseria_gonorrhoeae",
    timeout_sec: int = 300,
    skip_existing: bool = True,
    update_db: bool = False,
    db_path: Optional[str] = None,
) -> Dict[str, object]:
    if not amrfinder_available():
        raise RuntimeError(
            "AMRFinderPlus CLI ('amrfinder') is not installed or not in PATH.\n"
            "Run inside WSL2 Ubuntu / Conda / Docker:\n"
            "  conda install -c bioconda -c conda-forge ncbi-amrfinderplus\n"
            "  amrfinder -u"
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    log_file = out_dir / "batch.log"

    def log_line(msg: str, err: bool = False) -> None:
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = f"[{stamp}] {msg}"
        print(line, file=sys.stderr if err else sys.stdout)
        with log_file.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    version = get_amrfinder_version()
    update_msg = run_amrfinder_update(db_path=db_path) if update_db else None
    if update_msg:
        log_line(f"DB_UPDATE {update_msg}")

    db_args = build_amrfinder_db_args(db_path)
    files = sorted(p for p in fasta_dir.iterdir() if p.is_file() and p.suffix.lower() in FASTA_EXTENSIONS)
    if not files:
        raise FileNotFoundError(f"No FASTA files ({', '.join(FASTA_EXTENSIONS)}) found in {fasta_dir}")

    log_line(f"START batch files={len(files)} organism={organism} amrfinder={version or 'unknown'} db_args={db_args or 'default'}")

    succeeded = 0
    skipped = 0
    failed: List[Dict[str, str]] = []
    total_determinants = 0

    for idx, fp in enumerate(files, start=1):
        isolate_id = fp.stem
        out_tsv = out_dir / f"{isolate_id}.tsv"
        if skip_existing and out_tsv.exists() and out_tsv.stat().st_size > 0:
            skipped += 1
            log_line(f"[{idx}/{len(files)}] SKIP {isolate_id} (TSV already exists)")
            continue

        try:
            data = fp.read_bytes()
            qc = validate_fasta_bytes(fp.name, data)
            if qc.overallStatus == "fail":
                log_line(f"[{idx}/{len(files)}] WARN {isolate_id} failed QC ({qc.totalLengthBp:,} bp, {qc.invalidCharCount} invalid chars)")

            cmd = [
                "amrfinder",
                "--nucleotide",
                str(fp),
                "--organism",
                organism,
                "--plus",
                *db_args,
                "--output",
                str(out_tsv),
            ]
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=timeout_sec)
            dets = parse_amrfinder_tsv(out_tsv.read_text(encoding="utf-8", errors="replace"))
            total_determinants += len(dets)
            succeeded += 1
            log_line(f"[{idx}/{len(files)}] OK   {isolate_id} -> {len(dets)} target determinant(s)")
        except subprocess.TimeoutExpired:
            failed.append({"isolateId": isolate_id, "error": f"AMRFinderPlus timeout after {timeout_sec}s"})
            log_line(f"[{idx}/{len(files)}] FAIL {isolate_id}: timeout after {timeout_sec}s", err=True)
        except subprocess.CalledProcessError as exc:
            msg = (exc.stderr or exc.stdout or str(exc)).strip()
            failed.append({"isolateId": isolate_id, "error": msg[:500]})
            log_line(f"[{idx}/{len(files)}] FAIL {isolate_id}: {msg[:200]}", err=True)
        except Exception as exc:
            failed.append({"isolateId": isolate_id, "error": str(exc)[:500]})
            log_line(f"[{idx}/{len(files)}] FAIL {isolate_id}: {exc}", err=True)

    summary: Dict[str, object] = {
        "amrfinderVersion": version,
        "databaseUpdated": bool(update_db),
        "databaseUpdateOutput": update_msg,
        "organism": organism,
        "totalFiles": len(files),
        "succeeded": succeeded,
        "skipped": skipped,
        "failedCount": len(failed),
        "failed": failed,
        "totalTargetDeterminants": total_determinants,
        "logFile": str(log_file),
    }
    (out_dir / "batch_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    log_line(f"DONE succeeded={succeeded} skipped={skipped} failed={len(failed)} totalDeterminants={total_determinants}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run AMRFinderPlus over a folder of N. gonorrhoeae FASTAs.")
    parser.add_argument("--fasta-dir", required=True, help="Input directory containing .fasta/.fa/.fna assemblies.")
    parser.add_argument("--out-dir", default="data/amrfinder_tsvs", help="Output directory for <isolate_id>.tsv files.")
    parser.add_argument("--organism", default="Neisseria_gonorrhoeae")
    parser.add_argument("--timeout-sec", type=int, default=300)
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument("--update-db", action="store_true", help="Run `amrfinder -u` / `amrfinder_update` before processing.")
    parser.add_argument("--db-path", default=None, help="Optional custom AMRFinderPlus database directory (defaults to AMRFINDER_DB env var).")
    args = parser.parse_args()

    summary = process_directory(
        fasta_dir=Path(args.fasta_dir),
        out_dir=Path(args.out_dir),
        organism=args.organism,
        timeout_sec=args.timeout_sec,
        skip_existing=args.skip_existing,
        update_db=args.update_db,
        db_path=args.db_path,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
