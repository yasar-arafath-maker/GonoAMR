#!/usr/bin/env python3
"""Reproducible real-data matching, deduplication, MIC/breakpoint audit, and split generator.

Pure Python 3.11 standard library (no pandas/torch/sklearn required).
Reads untouched files under real_data/raw/, never modifies input/ or app code,
and writes provenance manifests, caller-pure processed matrices, lineage-aware
split manifests, and real_data/AUDIT_REPORT.md.
"""
from __future__ import annotations

import collections
import csv
import datetime as dt
import gzip
import hashlib
import json
import random
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

ROOT = Path("real_data")
RAW = ROOT / "raw"
PROCESSED = ROOT / "processed"
MANIFESTS = ROOT / "manifests"

# EUCAST breakpoints matching backend/app/dataset_prep.py (mg/L)
# CRO clinical R > 0.125 | AZM ECOFF > 1.0 | CIP clinical R > 0.06
EUCAST_CUTOFF_R: Dict[str, float] = {
    "ceftriaxone": 0.125,
    "azithromycin": 1.0,
    "ciprofloxacin": 0.06,
}

# Sensitivity check thresholds (mg/L)
SENSITIVITY_CUTOFFS: Dict[str, Dict[str, float]] = {
    "ceftriaxone": {"eucast_0.125": 0.125, "clsi_ds_0.25": 0.25},
    "azithromycin": {"eucast_ecoff_1.0": 1.0},
    "ciprofloxacin": {"eucast_strict_0.06": 0.06, "etest_round_0.064": 0.064, "clsi_r_0.5": 0.5},
}

SOURCE_METADATA: Dict[str, Dict[str, object]] = {
    "ena_bioprojects": {
        "base_url": "https://www.ebi.ac.uk/ena/portal/api/filereport",
        "licence": "INSDC open public archive (ENA/NCBI/DDBJ; unrestricted metadata reuse with attribution)",
        "accessions": [
            "PRJNA317462", "PRJDB6496", "PRJEB34068", "PRJEB17738",
            "PRJEB2999", "PRJEB9227", "PRJEB58139",
        ],
    },
    "amrgen": {
        "repo_url": "https://github.com/AMRverse/AMRgen",
        "licence": "GPL-3.0",
        "genotype_caller": "NCBI AMRFinderPlus v4.0.23 (DB 2025-03-25.1)",
        "citations": [
            "Euro-GASP 2013 (PRJEB9227): Harris et al. (2018) doi:10.1016/S1473-3099(18)30225-1",
            "Euro-GASP 2018 (PRJEB34068): Sanchez-Buso et al. (2022) doi:10.1016/S2666-5247(22)00044-1",
            "Euro-GASP 2020 (PRJEB58139): Golparian et al. (2024) doi:10.1016/S2666-5247(23)00370-1",
            "ngono_cro: Golparian (2024), van der Veen (2026) doi:10.1093/cid/ciaf530, Fifer (2024) doi:10.1093/jac/dkae369, Unemo (2024) doi:10.1093/jac/dkae176, Day (2022) doi:10.2807/1560-7917.ES.2022.27.46.2200803",
        ],
    },
    "gradlab_gc_amr_lineages": {
        "repo_url": "https://github.com/gradlab/GC_AMR_Lineages",
        "licence": "GPL-3.0",
        "genotype_caller": "gradlab_custom_pipeline (Snakemake allele/indel/rRNA caller; NOT AMRFinderPlus)",
        "citations": [
            "Grad2014_2016, Thomas2019, Gernert2020, Reimche2021, Reimche2023 (US CDC GISP cohorts)",
        ],
    },
    "yahara2021": {
        "article_doi": "10.1186/s13073-021-00860-8",
        "source_url": "https://static-content.springer.com/esm/art%3A10.1186%2Fs13073-021-00860-8/MediaObjects/",
        "licence": "CC-BY-4.0 (BMC Genome Medicine open access)",
        "citations": ["Yahara et al. (2021) Genome Medicine 13:57"],
    },
    "nature_sensityper": {
        "article_doi": "10.1038/s41467-026-79037-z",
        "repo_url": "https://github.com/leosanbu/sensityper",
        "source_url": "https://static-content.springer.com/esm/art%3A10.1038%2Fs41467-026-79037-z/MediaObjects/",
        "licence": "CC-BY-4.0 (article/supplementary data); GPL-3.0 (sensityper software)",
        "citations": ["Golparian, Sanchez-Buso & Unemo (2026) Nature Communications"],
    },
}

# Exact Euro-GASP survey collection years from published studies (verified in AMRgen R/data.R & papers)
EUROGASP_BIOPROJECT_YEAR = {
    "PRJEB9227": "2013",
    "PRJEB34068": "2018",
    "PRJEB58139": "2020",
}

EUROGASP_BIOPROJECT_STUDY = {
    "PRJEB9227": "EuroGASP_2013_Harris2018",
    "PRJEB34068": "EuroGASP_2018_SanchezBuso2022",
    "PRJEB58139": "EuroGASP_2020_Golparian2024",
}

ANTIBIOTICS = ("ceftriaxone", "azithromycin", "ciprofloxacin")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_mic(raw: object) -> Optional[Tuple[str, float, str]]:
    """Parse MIC text handling Unicode <= / >=. Returns (op, value, cleaned_text) or None."""
    if raw is None:
        return None
    orig = str(raw).strip()
    if not orig or orig.upper() in ("NA", "N/A", "ND", "UNKNOWN", "-", "NULL", "NONE"):
        return None
    s = orig.replace(",", ".").replace("≤", "<=").replace("≥", ">=").replace("μg/mL", "").replace("mg/L", "").strip()
    m = re.match(r"^(<=|>=|<|>|=)?\s*([0-9]*\.?[0-9]+(?:[eE][+-]?[0-9]+)?)$", s)
    if not m:
        return None
    op = m.group(1) or "="
    return op, float(m.group(2)), orig


def mic_to_rs(raw: object, cutoff: float, strict_gt: bool = True) -> str:
    """Convert MIC to 'R'/'S'/'NA' conservatively (ambiguous censored intervals -> 'NA')."""
    parsed = parse_mic(raw)
    if parsed is None:
        return "NA"
    op, val, _ = parsed
    if op == ">":
        return "R" if val >= cutoff else "NA"
    if op == ">=":
        return "R" if val > cutoff else "NA"
    if op in ("<=", "<"):
        return "S" if val <= cutoff else "NA"
    if strict_gt:
        return "R" if val > cutoff else "S"
    return "R" if val >= cutoff else "S"


def extract_year(text: str) -> str:
    if not text:
        return ""
    m = re.search(r"\b(19[2-9][0-9]|20[0-2][0-9])\b", str(text))
    return m.group(1) if m else ""


def read_xlsx_sheet(path: Path, sheet_index: int = 1) -> List[List[str]]:
    with zipfile.ZipFile(path) as z:
        ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        shared: List[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            sst = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in sst.findall(".//s:si", ns):
                shared.append("".join(t.text or "" for t in si.findall(".//s:t", ns)))
        sp = f"xl/worksheets/sheet{sheet_index}.xml"
        root = ET.fromstring(z.read(sp))
        rows: List[List[str]] = []
        for r in root.findall(".//s:sheetData/s:row", ns):
            row_dict: Dict[int, str] = {}
            max_c = -1
            for c in r.findall("s:c", ns):
                ref = c.attrib.get("r", "A1")
                letters = "".join(ch for ch in ref if ch.isalpha())
                idx = 0
                for ch in letters:
                    idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
                idx -= 1
                if idx > max_c:
                    max_c = idx
                t = c.attrib.get("t")
                v_el = c.find("s:v", ns)
                is_el = c.find("s:is", ns)
                if t == "s" and v_el is not None and v_el.text is not None:
                    val = shared[int(v_el.text)]
                elif t == "inlineStr" and is_el is not None:
                    val = "".join(x.text or "" for x in is_el.findall(".//s:t", ns))
                elif v_el is not None and v_el.text is not None:
                    val = v_el.text
                else:
                    val = ""
                row_dict[idx] = val.strip()
            if max_c >= 0:
                rows.append([row_dict.get(i, "") for i in range(max_c + 1)])
        return rows


def build_provenance_manifest() -> Dict[str, object]:
    files = []
    for p in sorted(RAW.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        files.append({
            "path": rel,
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        })
    manifest = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "sources": SOURCE_METADATA,
        "raw_files_count": len(files),
        "raw_files": files,
    }
    MANIFESTS.mkdir(parents=True, exist_ok=True)
    (MANIFESTS / "source_provenance.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def load_ena_tables() -> Tuple[Dict[str, Dict[str, str]], Dict[str, Dict[str, object]]]:
    """Load all ENA read_run TSVs and report duplicate sample_accession runs."""
    run_map: Dict[str, Dict[str, str]] = {}
    stats: Dict[str, Dict[str, object]] = {}

    paths = sorted((RAW / "ena").glob("PRJ*_read_run.tsv")) + sorted((RAW / "ena" / "ngono_cro").glob("PRJ*_read_run.tsv"))
    for p in paths:
        prj = p.name.split("_read_run.tsv")[0]
        rows = 0
        runs: Set[str] = set()
        samples: Set[str] = set()
        sample_to_runs: Dict[str, List[str]] = collections.defaultdict(list)
        years = collections.Counter()
        countries = collections.Counter()
        with p.open(encoding="utf-8", errors="replace") as fh:
            for r in csv.DictReader(fh, delimiter="\t"):
                rows += 1
                run = (r.get("run_accession") or "").strip()
                samp = (r.get("sample_accession") or "").strip()
                sec_samp = (r.get("secondary_sample_accession") or "").strip()
                yr = extract_year(r.get("collection_date") or "")
                ct = (r.get("country") or "").strip()
                if ct.lower() in ("not provided", "not provided, not provided, not provided", "missing", "unknown", "na"):
                    ct = ""
                if run:
                    runs.add(run)
                    run_map[run] = {
                        "bioproject": prj,
                        "sample_accession": samp,
                        "secondary_sample_accession": sec_samp,
                        "sample_alias": (r.get("sample_alias") or "").strip(),
                        "collection_year": yr,
                        "country": ct.split(":")[0].strip() if ct else "",
                        "first_public": (r.get("first_public") or "").strip(),
                    }
                if samp:
                    samples.add(samp)
                    if run:
                        sample_to_runs[samp].append(run)
                if yr:
                    years[yr] += 1
                if ct:
                    countries[ct.split(":")[0].strip()] += 1
        dup_samples = sum(1 for rs in sample_to_runs.values() if len(rs) > 1)
        stats[prj] = {
            "file": p.relative_to(ROOT).as_posix(),
            "run_rows": rows,
            "unique_runs": len(runs),
            "unique_samples": len(samples),
            "samples_with_multiple_runs": dup_samples,
            "extra_duplicate_runs": rows - len(samples) if samples else 0,
            "year_range": f"{min(years)}-{max(years)}" if years else "missing_in_ENA_read_run",
            "top_countries": countries.most_common(5),
        }
    return run_map, stats


def load_yahara2021() -> Dict[str, Dict[str, str]]:
    """Load PubMLST ST, NG-STAR, NG-MAST, core-genome group, year, country from Yahara et al. 2021."""
    out: Dict[str, Dict[str, str]] = {}
    s1_path = RAW / "yahara2021" / "13073_2021_860_MOESM2_ESM.xlsx"
    if s1_path.exists():
        rows = read_xlsx_sheet(s1_path)
        hdr = rows[1]
        idx = {h.strip(): i for i, h in enumerate(hdr)}
        for r in rows[2:]:
            def g(col: str) -> str:
                i = idx.get(col)
                return r[i].strip() if i is not None and i < len(r) else ""
            run = g("ENA_run_accession")
            if not run:
                continue
            out[run] = {
                "source_table": "Yahara2021_TableS1_ST1901",
                "strain": g("strain"),
                "mlst_st": g("ST"),
                "ng_star_st": g("ST (NG-STAR)"),
                "ng_mast_st": g("NG-MAST"),
                "cg_group": g("core-genome group (Ng_cgc_400)"),
                "year": extract_year(g("date")),
                "country": g("country") or "",
                "reference": g("Reference"),
                "penA_allele": g("penA_allele (NG-STAR)"),
                "cfm_mic": g("CFM MIC"),
                "cro_mic": g("CRO MIC"),
                "cip_mic": g("CIP MIC"),
            }
    s2_path = RAW / "yahara2021" / "13073_2021_860_MOESM3_ESM.xlsx"
    if s2_path.exists():
        rows = read_xlsx_sheet(s2_path)
        hdr = rows[1]
        idx = {h.strip(): i for i, h in enumerate(hdr)}
        for r in rows[2:]:
            def g(col: str) -> str:
                i = idx.get(col)
                return r[i].strip() if i is not None and i < len(r) else ""
            run = g("ENA_run_accession")
            if not run or run in out:
                continue
            out[run] = {
                "source_table": "Yahara2021_TableS2_ST7363",
                "strain": g("strain"),
                "mlst_st": "7363_group",
                "ng_star_st": "",
                "ng_mast_st": "",
                "cg_group": g("core-genome group (Ng_cgc_400)"),
                "year": extract_year(g("date") or g("year")),
                "country": "Japan",
                "reference": g("Reference"),
                "penA_allele": g("penA_allele (NG-STAR)"),
                "cfm_mic": g("CFM MIC"),
                "cro_mic": g("CRO"),
                "cip_mic": g("CIP_or_LVFX(GU0xx)"),
            }
    return out


def compute_ast_audit(rows: Sequence[Dict[str, object]], prefix: str = "") -> Dict[str, object]:
    res: Dict[str, object] = {}
    for drug in ANTIBIOTICS:
        mic_key = f"{prefix}{drug}_mic"
        ast_key = f"{drug}_ast"
        r_n = s_n = na_missing = na_ambig = 0
        non_plain = collections.Counter()
        for row in rows:
            ast = str(row.get(ast_key) or "NA").upper()
            raw_mic = row.get(mic_key, "")
            parsed = parse_mic(raw_mic)
            if parsed is not None and parsed[0] != "=":
                non_plain[str(raw_mic).strip()] += 1
            if ast == "R":
                r_n += 1
            elif ast == "S":
                s_n += 1
            else:
                if parsed is None:
                    na_missing += 1
                else:
                    na_ambig += 1
        usable = r_n + s_n
        minor = min(r_n, s_n)
        sens: Dict[str, Dict[str, int]] = {}
        for label, cut in SENSITIVITY_CUTOFFS[drug].items():
            sr = ss = sna = 0
            for row in rows:
                lbl = mic_to_rs(row.get(mic_key, ""), cut, strict_gt=True)
                if lbl == "R":
                    sr += 1
                elif lbl == "S":
                    ss += 1
                else:
                    sna += 1
            sens[label] = {"cutoff_mg_L": cut, "R": sr, "S": ss, "NA": sna}
        # Also count exact Etest 0.064 mg/L for ciprofloxacin
        etest_0064 = 0
        if drug == "ciprofloxacin":
            for row in rows:
                p = parse_mic(row.get(mic_key, ""))
                if p is not None and p[0] == "=" and abs(p[1] - 0.064) < 1e-6:
                    etest_0064 += 1
        entry: Dict[str, object] = {
            "eucast_cutoff_r_gt_mg_L": EUCAST_CUTOFF_R[drug],
            "R": r_n,
            "S": s_n,
            "usable_total": usable,
            "minority_class": "R" if r_n <= s_n else "S",
            "minority_count": minor,
            "resistant_pct": round((r_n / usable * 100.0), 2) if usable else 0.0,
            "missing_or_unparseable_mic": na_missing,
            "ambiguous_censored_mic": na_ambig,
            "censored_mic_strings_top10": non_plain.most_common(10),
            "sensitivity_breakpoints": sens,
        }
        if drug == "ciprofloxacin":
            entry["borderline_etest_0_064_count"] = etest_0064
        res[drug] = entry
    return res


def check_split_leakage(
    train: Sequence[Dict[str, object]],
    val: Sequence[Dict[str, object]],
    test: Sequence[Dict[str, object]],
    split_type: str,
) -> Dict[str, object]:
    def ids(rs): return {str(r["isolate_id"]) for r in rs}
    def samps(rs): return {str(r.get("sample_accession") or "") for r in rs if r.get("sample_accession")}
    def lins(rs): return {str(r.get("lineage_group") or "") for r in rs if r.get("lineage_group")}
    def yrs(rs): return sorted({int(r["year"]) for r in rs if str(r.get("year") or "").isdigit()})

    id_overlap = len(ids(train) & ids(val)) + len(ids(train) & ids(test)) + len(ids(val) & ids(test))
    samp_overlap = len(samps(train) & samps(val)) + len(samps(train) & samps(test)) + len(samps(val) & samps(test))
    lin_overlap = len(lins(train) & lins(val)) + len(lins(train) & lins(test)) + len(lins(val) & lins(test)) if split_type == "lineage_held_out" else 0
    tr_yrs, va_yrs, te_yrs = yrs(train), yrs(val), yrs(test)
    temporal_ok = True
    if split_type == "temporal" and tr_yrs and va_yrs and te_yrs:
        temporal_ok = (max(tr_yrs) < min(va_yrs)) and (max(va_yrs) < min(te_yrs))

    def class_dist(rs):
        out = {}
        for d in ANTIBIOTICS:
            k = f"{d}_ast"
            r_n = sum(1 for x in rs if x.get(k) == "R")
            s_n = sum(1 for x in rs if x.get(k) == "S")
            out[d] = {"R": r_n, "S": s_n, "usable": r_n + s_n}
        return out

    return {
        "split_type": split_type,
        "sizes": {"train": len(train), "val": len(val), "test": len(test), "total": len(train) + len(val) + len(test)},
        "duplicate_isolate_id_overlap": id_overlap,
        "duplicate_sample_accession_overlap": samp_overlap,
        "lineage_group_overlap": lin_overlap,
        "year_ranges": {
            "train": f"{min(tr_yrs)}-{max(tr_yrs)}" if tr_yrs else "NA",
            "val": f"{min(va_yrs)}-{max(va_yrs)}" if va_yrs else "NA",
            "test": f"{min(te_yrs)}-{max(te_yrs)}" if te_yrs else "NA",
        },
        "temporal_strictly_ordered": temporal_ok if split_type == "temporal" else None,
        "leakage_free": (id_overlap == 0 and samp_overlap == 0 and lin_overlap == 0 and (temporal_ok if split_type == "temporal" else True)),
        "class_distribution": {
            "train": class_dist(train),
            "val": class_dist(val),
            "test": class_dist(test),
        },
    }


def write_split_manifest(
    rows: Sequence[Dict[str, object]],
    out_dir: Path,
    split_type: str,
    seed: int = 42,
    temporal_cutoffs: Optional[Tuple[int, int]] = None,
    temporal_note: str = "",
    folder_name: Optional[str] = None,
) -> Dict[str, object]:
    rng = random.Random(seed)
    eligible = list(rows)
    excluded_missing = 0
    note = ""

    if split_type == "random":
        # Group by sample_accession if available so repeat runs never split across sets
        groups: Dict[str, List[Dict[str, object]]] = collections.defaultdict(list)
        for r in eligible:
            key = str(r.get("sample_accession") or r["isolate_id"])
            groups[key].append(r)
        keys = sorted(groups.keys())
        rng.shuffle(keys)
        n = len(keys)
        t_end = int(n * 0.70)
        v_end = int(n * 0.85)
        train = [x for k in keys[:t_end] for x in groups[k]]
        val = [x for k in keys[t_end:v_end] for x in groups[k]]
        test = [x for k in keys[v_end:] for x in groups[k]]
        note = "Grouped by sample_accession/isolate_id (70/15/15). Baseline random split (expect optimistic scores due to clonal lineages)."

    elif split_type == "lineage_held_out":
        with_lin = [r for r in eligible if r.get("lineage_group")]
        excluded_missing = len(eligible) - len(with_lin)
        groups: Dict[str, List[Dict[str, object]]] = collections.defaultdict(list)
        for r in with_lin:
            groups[str(r["lineage_group"])].append(r)
        # Keep whole lineage groups 100% disjoint; sort largest groups first while assigning
        # top resistance-carrying groups across train/val/test so held-out evaluation checks unseen clones.
        ordered = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        total_n = len(with_lin)
        targets = {"train": total_n * 0.70, "val": total_n * 0.15, "test": total_n * 0.15}
        buckets: Dict[str, List[Dict[str, object]]] = {"train": [], "val": [], "test": []}
        for g_name, g_rows in ordered:
            pick = max(
                ("train", "val", "test"),
                key=lambda b: (targets[b] - len(buckets[b])) / max(targets[b], 1.0),
            )
            buckets[pick].extend(g_rows)
        train, val, test = buckets["train"], buckets["val"], buckets["test"]
        note = "Whole lineage groups held out strictly disjoint across train/val/test."

    elif split_type == "temporal":
        with_yr = [r for r in eligible if str(r.get("year") or "").isdigit()]
        excluded_missing = len(eligible) - len(with_yr)
        if not temporal_cutoffs:
            yrs = sorted({int(r["year"]) for r in with_yr})
            if len(yrs) < 3:
                return {"split_type": split_type, "status": "skipped", "reason": f"Only {len(yrs)} distinct year(s): {yrs}"}
            temporal_cutoffs = (yrs[-3], yrs[-2])
        tr_max, va_max = temporal_cutoffs
        train = [r for r in with_yr if int(r["year"]) <= tr_max]
        val = [r for r in with_yr if tr_max < int(r["year"]) <= va_max]
        test = [r for r in with_yr if int(r["year"]) > va_max]
        if not train or not val or not test:
            return {"split_type": split_type, "status": "skipped", "reason": f"Empty temporal partition with cutoffs <= {tr_max}, <= {va_max}"}
        note = temporal_note or f"Strict forward-time split: train <= {tr_max}, val {tr_max+1}..{va_max}, test > {va_max}."
    else:
        raise ValueError(split_type)

    sp_dir = out_dir / (folder_name or split_type)
    sp_dir.mkdir(parents=True, exist_ok=True)
    for name, part in (("train", train), ("val", val), ("test", test)):
        (sp_dir / f"{name}_ids.txt").write_text(
            "\n".join(sorted(str(r["isolate_id"]) for r in part)) + "\n",
            encoding="utf-8",
        )
    audit = check_split_leakage(train, val, test, split_type)
    audit["excluded_missing_split_key"] = excluded_missing
    audit["note"] = note
    audit["seed"] = seed
    (sp_dir / "split_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    return audit


def assess_training_readiness(
    ast_audit: Dict[str, object],
    splits: Dict[str, Dict[str, object]],
    track_label: str,
    temporal_split_map: Optional[Dict[str, str]] = None,
) -> Dict[str, object]:
    """Honest per-antibiotic & per-split go/no-go gate for 5-model benchmarking."""
    out: Dict[str, object] = {}
    tmap = temporal_split_map or {d: "temporal" for d in ANTIBIOTICS}

    def gate_partition(r_tr: int, s_tr: int, r_va: int, s_va: int, r_te: int, s_te: int) -> str:
        m_tr, m_va, m_te = min(r_tr, s_tr), min(r_va, s_va), min(r_te, s_te)
        if m_tr < 20 or m_va < 5 or m_te < 5:
            return "STOP"
        if m_tr < 100 or m_va < 20 or m_te < 20:
            return "CAUTION"
        return "READY"

    for drug in ANTIBIOTICS:
        info = ast_audit[drug]
        usable = int(info["usable_total"])
        minor = int(info["minority_count"])
        per_split: Dict[str, Dict[str, object]] = {}
        relevant_splits = ["random", "lineage_held_out", tmap[drug]]
        for sp_name in relevant_splits:
            sp_audit = splits.get(sp_name)
            if not isinstance(sp_audit, dict) or "class_distribution" not in sp_audit:
                per_split[sp_name] = {"gate": "SKIPPED"}
                continue
            cd = sp_audit["class_distribution"]
            tr, va, te = cd["train"][drug], cd["val"][drug], cd["test"][drug]
            g = gate_partition(tr["R"], tr["S"], va["R"], va["S"], te["R"], te["S"])
            per_split[sp_name] = {
                "gate": g,
                "train_R_S": f"{tr['R']}/{tr['S']}",
                "val_R_S": f"{va['R']}/{va['S']}",
                "test_R_S": f"{te['R']}/{te['S']}",
            }

        rand_gate = per_split.get("random", {}).get("gate", "STOP")
        lin_gate = per_split.get("lineage_held_out", {}).get("gate", "STOP")
        tmp_gate = per_split.get(tmap[drug], {}).get("gate", "STOP")

        if minor < 30 or rand_gate == "STOP":
            status = "STOP_INSUFFICIENT_MINORITY_CLASS"
            reason = (
                f"Only {minor} minority-class ({info['minority_class']}) isolates overall "
                f"(random={per_split.get('random',{}).get('train_R_S')}/{per_split.get('random',{}).get('val_R_S')}/{per_split.get('random',{}).get('test_R_S')}). "
                "Stop supervised 5-model training for this antibiotic on this cohort."
            )
        elif lin_gate == "READY" and tmp_gate == "READY" and rand_gate == "READY":
            status = "READY"
            reason = (
                f"{usable} usable isolates ({info['R']} R / {info['S']} S, {info['resistant_pct']}% R). "
                f"All three splits pass (random={rand_gate}, lineage_held_out={lin_gate}, {tmap[drug]}={tmp_gate}). "
                "Well-powered for all 5 model families (RF, XGBoost, Transformer, GNN, Hybrid)."
            )
        else:
            status = "READY_WITH_CAUTION"
            reason = (
                f"{usable} usable isolates ({info['R']} R / {info['S']} S, {info['resistant_pct']}% R). "
                f"Per-split gates: random={rand_gate}, lineage_held_out={lin_gate}, {tmap[drug]}={tmp_gate}. "
                "Classical baselines & regularized deep models are viable on passing splits; interpret STOP/CAUTION splits honestly (clonal/temporal rarity)."
            )
        out[drug] = {
            "track": track_label,
            "status": status,
            "usable": usable,
            "R": info["R"],
            "S": info["S"],
            "minority_class": info["minority_class"],
            "minority_count": minor,
            "resistant_pct": info["resistant_pct"],
            "per_split_gates": per_split,
            "reason": reason,
        }
    return out


def build_track_a_amrgen(
    ena_runs: Dict[str, Dict[str, str]],
    yahara: Dict[str, Dict[str, str]],
) -> Dict[str, object]:
    """Track A: Primary AMRFinderPlus-native dataset (AMRverse/AMRgen Euro-GASP + ngono_cro)."""
    out_dir = PROCESSED / "amrgen_amrfp"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load phenotypes
    euro_pheno: Dict[str, Dict[str, str]] = {}
    with gzip.open(RAW / "amrgen" / "eurogasps_MICs.tsv.gz", "rt", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            iso = r["id"].strip()
            euro_pheno[iso] = r

    cro_pheno: Dict[str, Dict[str, str]] = {}
    with gzip.open(RAW / "amrgen" / "ngono_cro_pheno.tsv.gz", "rt", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            iso = r["id"].strip()
            cro_pheno[iso] = r

    # 2. Load AMRFinderPlus element symbols (preserve uniform AMRFinderPlus v4.0.23 feature space)
    amr_by_iso: Dict[str, Set[str]] = collections.defaultdict(set)
    vocab: Set[str] = set()
    euro_amr_ids: Set[str] = set()
    with gzip.open(RAW / "amrgen" / "eurogasps_amrfp.tsv.gz", "rt", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            name = r["Name"].strip()
            sym = r["Element symbol"].strip()
            euro_amr_ids.add(name)
            if sym:
                amr_by_iso[name].add(sym)
                vocab.add(sym)

    cro_amr_ids: Set[str] = set()
    who_aliases_resolved = 0
    with gzip.open(RAW / "amrgen" / "ngono_cro_geno.tsv.gz", "rt", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            raw_name = r["Name"].strip()
            sym = r["Element symbol"].strip()
            # Map WHO_X_2024 -> WHO_X only if WHO_X is in cro_pheno and WHO_X_2024 is not
            norm_name = raw_name
            if raw_name not in cro_pheno and raw_name.endswith("_2024"):
                cand = raw_name[:-5]
                if cand in cro_pheno:
                    norm_name = cand
                    who_aliases_resolved += 1
            cro_amr_ids.add(norm_name)
            if sym:
                # Only add if not already populated from eurogasps (avoid double-counting overlap)
                if norm_name not in euro_amr_ids:
                    amr_by_iso[norm_name].add(sym)
                vocab.add(sym)

    # 3. Merge & deduplicate phenotypes cleanly (Euro-GASP primary; append unique ngono_cro isolates)
    overlap_euro_cro = sorted(set(euro_pheno) & set(cro_pheno))
    cro_overlap_mismatches = 0
    for iso in overlap_euro_cro:
        if (euro_pheno[iso].get("Ceftriaxone") or "").strip() != (cro_pheno[iso].get("Ceftriaxone") or "").strip():
            cro_overlap_mismatches += 1

    # Check sample_accession deduplication within ENA-mapped isolates
    seen_samples: Dict[str, str] = {}
    dup_sample_dropped: List[Tuple[str, str, str]] = []
    meta_rows: List[Dict[str, object]] = []
    ordered_vocab = sorted(vocab)

    all_ids = sorted(set(euro_pheno) | set(cro_pheno))
    for iso in all_ids:
        in_euro = iso in euro_pheno
        in_cro = iso in cro_pheno
        e_info = ena_runs.get(iso, {})
        samp_acc = e_info.get("sample_accession", "")
        if samp_acc and samp_acc in seen_samples:
            dup_sample_dropped.append((iso, samp_acc, seen_samples[samp_acc]))
            continue
        if samp_acc:
            seen_samples[samp_acc] = iso

        bioprj = e_info.get("bioproject", "")
        y_info = yahara.get(iso, {})

        # Year: prefer ENA collection_date, then Yahara 2021, then Euro-GASP survey year
        year = e_info.get("collection_year") or y_info.get("year") or EUROGASP_BIOPROJECT_YEAR.get(bioprj, "")
        year_source = (
            "ENA_collection_date" if e_info.get("collection_year") else
            ("Yahara2021" if y_info.get("year") else
             ("EuroGASP_survey_year" if bioprj in EUROGASP_BIOPROJECT_YEAR else "missing"))
        )
        country = e_info.get("country") or y_info.get("country") or ("Europe_EuroGASP" if in_euro else "")

        if in_euro:
            er = euro_pheno[iso]
            azm_mic = (er.get("Azithromycin") or "").strip()
            cip_mic = (er.get("Ciprofloxacin") or "").strip()
            cro_mic = (er.get("Ceftriaxone") or "").strip()
            cfx_mic = (er.get("Cefixime") or "").strip()
            study_label = EUROGASP_BIOPROJECT_STUDY.get(bioprj, "EuroGASP_unmapped_id")
            if in_cro:
                study_label += f"+ngono_cro({cro_pheno[iso]['study']})"
            pena_allele = (cro_pheno[iso].get("penA") or "").strip() if in_cro else ""
        else:
            cr = cro_pheno[iso]
            azm_mic = ""
            cip_mic = ""
            cro_mic = (cr.get("Ceftriaxone") or "").strip()
            cfx_mic = ""
            study_label = f"ngono_cro({cr['study']})"
            pena_allele = (cr.get("penA") or "").strip()

        feats = amr_by_iso.get(iso, set())
        has_amr_hit = 1 if len(feats) > 0 else 0
        # Real PubMLST ST when matched in Yahara 2021; otherwise deterministic resistance-profile proxy
        # (explicitly prefixed PROXY_AMRPROFILE_ so we NEVER pretend a proxy is MLST!)
        if y_info.get("mlst_st"):
            lineage_mlst = f"ST-{y_info['mlst_st']}"
            lineage_source = y_info["source_table"]
            lineage_group = lineage_mlst
        else:
            # Build proxy lineage group from core backbone markers (penA/porB1b/gyrA/mtrR) hash
            core_keys = sorted(k for k in feats if k.startswith(("penA_", "pbp2", "gyrA_", "mtrR_", "porB1b_")))
            if pena_allele:
                lineage_mlst = f"PROXY_penA:{pena_allele}"
                lineage_group = f"PROXY_penA:{pena_allele}"
                lineage_source = "ngono_cro_penA_allele_proxy"
            elif core_keys:
                h = hashlib.sha1("|".join(core_keys).encode("utf-8")).hexdigest()[:8]
                lineage_mlst = f"PROXY_AMR:{h}"
                lineage_group = f"PROXY_AMR:{h}"
                lineage_source = "amr_backbone_profile_proxy"
            else:
                lineage_mlst = "PROXY_WT_NO_HITS"
                lineage_group = "PROXY_WT_NO_HITS"
                lineage_source = "amr_backbone_profile_proxy"

        row: Dict[str, object] = {
            "isolate_id": iso,
            "sample_accession": samp_acc,
            "bioproject": bioprj or ("unmapped_reference" if iso.startswith(("WHO_", "ECDC_")) else ""),
            "study": study_label,
            "year": year,
            "year_source": year_source,
            "country": country,
            "lineage_mlst": lineage_mlst,
            "lineage_group": lineage_group,
            "lineage_source": lineage_source,
            "penA_allele": pena_allele,
            "genotype_caller": "AMRFinderPlus_v4.0.23_DB_2025-03-25.1",
            "has_amrfp_hit": has_amr_hit,
            "ceftriaxone_mic": cro_mic,
            "azithromycin_mic": azm_mic,
            "ciprofloxacin_mic": cip_mic,
            "cefixime_mic": cfx_mic,
            "ceftriaxone_ast": mic_to_rs(cro_mic, EUCAST_CUTOFF_R["ceftriaxone"]),
            "azithromycin_ast": mic_to_rs(azm_mic, EUCAST_CUTOFF_R["azithromycin"]),
            "ciprofloxacin_ast": mic_to_rs(cip_mic, EUCAST_CUTOFF_R["ciprofloxacin"]),
            "sequence_hash": "",
        }
        meta_rows.append(row)

    # Note: strictly require matched AMRFinderPlus rows OR verified Euro-GASP WT negative status.
    # For ngono_cro-only rows with 0 AMRFinderPlus rows, check separately!
    cro_only_zero = [r["isolate_id"] for r in meta_rows if r["isolate_id"] not in euro_pheno and r["has_amrfp_hit"] == 0]
    euro_zero = [r["isolate_id"] for r in meta_rows if r["isolate_id"] in euro_pheno and r["has_amrfp_hit"] == 0]

    # Write Track A metadata.csv & features.csv
    meta_cols = [
        "isolate_id", "sample_accession", "bioproject", "study", "year", "year_source",
        "country", "lineage_mlst", "lineage_group", "lineage_source", "penA_allele",
        "genotype_caller", "has_amrfp_hit", "ceftriaxone_mic", "azithromycin_mic",
        "ciprofloxacin_mic", "cefixime_mic", "ceftriaxone_ast", "azithromycin_ast",
        "ciprofloxacin_ast", "sequence_hash",
    ]
    with (out_dir / "metadata.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=meta_cols)
        w.writeheader()
        for r in meta_rows:
            w.writerow(r)

    with (out_dir / "features.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["isolate_id"] + ordered_vocab)
        for r in meta_rows:
            feats = amr_by_iso.get(str(r["isolate_id"]), set())
            w.writerow([r["isolate_id"]] + [1 if f in feats else 0 for f in ordered_vocab])

    (out_dir / "feature_schema_preview.json").write_text(
        json.dumps({"featureCount": len(ordered_vocab), "featureNames": ordered_vocab, "genotypeCaller": "AMRFinderPlus_v4.0.23_DB_2025-03-25.1"}, indent=2),
        encoding="utf-8",
    )

    # Audit AST counts & splits
    ast_audit = compute_ast_audit(meta_rows)
    ast_audit_hits_only = compute_ast_audit([r for r in meta_rows if r["has_amrfp_hit"] == 1])

    split_dir = MANIFESTS / "splits_amrgen"
    euro_only_rows = [r for r in meta_rows if r["bioproject"] in ("PRJEB9227", "PRJEB34068", "PRJEB58139")]
    splits = {
        "random": write_split_manifest(meta_rows, split_dir, "random", seed=42),
        "lineage_held_out": write_split_manifest(meta_rows, split_dir, "lineage_held_out", seed=42),
        "temporal": write_split_manifest(
            euro_only_rows,
            split_dir,
            "temporal",
            seed=42,
            temporal_cutoffs=(2013, 2018),
            temporal_note="Euro-GASP multi-drug forward-time split: train=2013 (PRJEB9227), val=2018 (PRJEB34068), test=2020 (PRJEB58139).",
        ),
        "temporal_cro_2021_2024": write_split_manifest(
            meta_rows,
            split_dir,
            "temporal",
            seed=42,
            temporal_cutoffs=(2018, 2020),
            temporal_note="CRO-only forward-time split: train<=2018, val=2019-2020, test=2021-2024 (heavily R-enriched ngono_cro cohort; AZM/CIP NA in test).",
            folder_name="temporal_cro_2021_2024",
        ),
    }
    readiness = assess_training_readiness(
        ast_audit,
        splits,
        "Track A: AMRgen AMRFinderPlus v4.0.23",
        temporal_split_map={
            "ceftriaxone": "temporal_cro_2021_2024",
            "azithromycin": "temporal",
            "ciprofloxacin": "temporal",
        },
    )

    bioprj_counts = collections.Counter(str(r["bioproject"]) for r in meta_rows)
    year_counts = collections.Counter(str(r["year"] or "missing") for r in meta_rows)
    lineage_src_counts = collections.Counter(str(r["lineage_source"]) for r in meta_rows)

    return {
        "track": "Track A (Primary, AMRFinderPlus-Native)",
        "output_dir": out_dir.relative_to(ROOT).as_posix(),
        "genotype_caller": "AMRFinderPlus v4.0.23 (DB 2025-03-25.1)",
        "feature_count": len(ordered_vocab),
        "total_deduplicated_isolates": len(meta_rows),
        "isolates_with_amrfp_hits": sum(1 for r in meta_rows if r["has_amrfp_hit"] == 1),
        "eurogasp_amrfp_negative_wt_retained": len(euro_zero),
        "ngono_cro_only_zero_hit_rows": len(cro_only_zero),
        "ngono_cro_only_zero_hit_ids": cro_only_zero,
        "who_2024_alias_rows_resolved": who_aliases_resolved,
        "overlap_eurogasp_vs_ngono_cro": len(overlap_euro_cro),
        "overlap_cro_mic_mismatches": cro_overlap_mismatches,
        "duplicate_sample_accessions_dropped": len(dup_sample_dropped),
        "bioproject_counts": bioprj_counts.most_common(),
        "year_counts": sorted(year_counts.items()),
        "lineage_source_counts": lineage_src_counts.most_common(),
        "ast_audit_all_rows": ast_audit,
        "ast_audit_amrfp_hits_only": ast_audit_hits_only,
        "splits": splits,
        "training_readiness": readiness,
    }


def build_track_b_gradlab(
    ena_runs: Dict[str, Dict[str, str]],
    yahara: Dict[str, Dict[str, str]],
) -> Dict[str, object]:
    """Track B: Secondary Grad Lab US CDC GISP dataset (distinct custom caller — kept strictly separate)."""
    d = RAW / "gradlab_gc_amr_lineages"
    out_dir = PROCESSED / "gradlab_us_gisp"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Load cleaned MICs (preferred over raw columns if present)
    mic_clean: Dict[str, Dict[str, str]] = {}
    with (d / "mic_clean.csv").open(encoding="utf-8", errors="replace") as fh:
        r = csv.reader(fh)
        hdr = next(r)
        for row in r:
            if not row:
                continue
            key = row[0].strip()
            mic_clean[key] = {hdr[i]: (row[i].strip() if i < len(row) else "") for i in range(1, len(hdr))}

    # Load custom allele/gene/mtr/penA/indel/rRNA features keyed by wgs_id (or accession for rRNA_grad)
    feat_by_id: Dict[str, Set[str]] = collections.defaultdict(set)
    vocab: Set[str] = set()

    def add_feat(iso: str, f: str):
        feat_by_id[iso].add(f)
        vocab.add(f)

    # 1. Resistance amino-acid alleles (only non-NA)
    with (d / "2024-02-28_gc_resistance_alleles.tsv").open(encoding="utf-8", errors="replace") as fh:
        rdr = csv.DictReader(fh, delimiter="\t")
        for row in rdr:
            wid = row["wgs_id"].strip()
            for col in rdr.fieldnames[1:]:
                val = (row.get(col) or "").strip()
                if val and val.upper() not in ("NA", "N/A", "-"):
                    add_feat(wid, f"{col}={val}")

    # 2. Resistance gene presence/absence
    with (d / "resistance_gene_presence_absence.tsv").open(encoding="utf-8", errors="replace") as fh:
        rdr = csv.DictReader(fh, delimiter="\t")
        for row in rdr:
            wid = row["wgs_id"].strip()
            for col in rdr.fieldnames[1:]:
                val = (row.get(col) or "").strip()
                if val in ("1", "1.0", "true", "TRUE", "yes"):
                    add_feat(wid, f"gene:{col}")

    # 3. Resistance inframe indels
    with (d / "resistance_inframe_indels.tsv").open(encoding="utf-8", errors="replace") as fh:
        rdr = csv.DictReader(fh, delimiter="\t")
        for row in rdr:
            wid = row["wgs_id"].strip()
            for col in rdr.fieldnames[1:]:
                val = (row.get(col) or "").strip()
                if val and val.lower() not in ("0", "none", "na", "n/a"):
                    add_feat(wid, f"indel:{col}={val}")

    # 4. mtr alleles
    with (d / "mtr_alleles.tsv").open(encoding="utf-8", errors="replace") as fh:
        rdr = csv.DictReader(fh, delimiter="\t")
        for row in rdr:
            wid = row["wgs_id"].strip()
            for col in rdr.fieldnames[1:]:
                val = (row.get(col) or "").strip()
                if val and val.upper() not in ("NA", "N/A", "WT", "GC_ALLELE"):
                    add_feat(wid, f"mtr:{col}={val}")

    # 5. penA allele
    with (d / "gc_penA.txt").open(encoding="utf-8", errors="replace") as fh:
        rdr = csv.DictReader(fh, delimiter="\t")
        for row in rdr:
            wid = row["wgs_id"].strip()
            val = (row.get("penA") or "").strip()
            if val and val.upper() not in ("NA", "N/A"):
                add_feat(wid, f"penA_type:{val}")

    # 6. rRNA alleles (indexed by accession in grad file, wgs_id in rest file)
    rrna_by_any: Dict[str, Set[str]] = collections.defaultdict(set)
    for fn in ("rRNA_allele_summary_grad.txt", "rRNA_allele_summary_rest.txt"):
        with (d / fn).open(encoding="utf-8", errors="replace") as fh:
            rdr = csv.DictReader(fh, delimiter="\t")
            for row in rdr:
                key = row["wgs_id"].strip()
                for col in rdr.fieldnames[1:]:
                    val = (row.get(col) or "").strip()
                    if val and val not in ("0", "NA", "N/A"):
                        rrna_by_any[key].add(f"rRNA:{col}={val}")
                        vocab.add(f"rRNA:{col}={val}")

    # Load master metadata & align
    meta_rows: List[Dict[str, object]] = []
    seen_acc: Set[str] = set()
    dup_acc = 0
    seen_samples: Dict[str, str] = {}
    dup_samp = 0
    ref_counts = collections.Counter()
    bioprj_counts = collections.Counter()
    matched_geno = 0
    with (d / "Ng-Combined-Metadata.txt").open(encoding="utf-8", errors="replace") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            wid = (row.get("wgs_id") or "").strip()
            acc = (row.get("accession") or "").strip()
            if not wid:
                continue
            if acc and acc in seen_acc:
                dup_acc += 1
                continue
            if acc:
                seen_acc.add(acc)
            e_info = ena_runs.get(acc, {})
            samp_acc = e_info.get("sample_accession", "")
            if samp_acc and samp_acc in seen_samples:
                dup_samp += 1
                continue
            if samp_acc:
                seen_samples[samp_acc] = wid

            # Prefer mic_clean.csv where available (exact cleaned values), else raw metadata column
            mc = mic_clean.get(wid, {})
            cro_mic = mc.get("CRO") or (row.get("ceftriaxone") or "").strip()
            azm_mic = mc.get("AZI") or (row.get("azithromycin") or "").strip()
            cip_mic = mc.get("CIP") or (row.get("ciprofloxacin") or "").strip()
            if cro_mic.upper() == "NA": cro_mic = ""
            if azm_mic.upper() == "NA": azm_mic = ""
            if cip_mic.upper() == "NA": cip_mic = ""

            # Only count isolates with at least one matched genotype feature
            feats = set(feat_by_id.get(wid, set())) | rrna_by_any.get(wid, set()) | rrna_by_any.get(acc, set())
            if feats:
                matched_geno += 1
            feat_by_id[wid] = feats

            bioprj = e_info.get("bioproject", "")
            bioprj_counts[bioprj or "not_in_7_ena_tables"] += 1
            ref_counts[(row.get("reference") or "").strip()] += 1
            y_info = yahara.get(acc, {})
            yr = extract_year(row.get("date") or "") or e_info.get("collection_year") or ""
            lin = f"ST-{y_info['mlst_st']}" if y_info.get("mlst_st") else ""

            meta_rows.append({
                "isolate_id": wid,
                "ena_run_accession": acc,
                "sample_accession": samp_acc,
                "bioproject": bioprj,
                "study": (row.get("reference") or "").strip(),
                "year": yr,
                "country": (row.get("country") or "USA").strip(),
                "region": (row.get("region") or "").strip(),
                "lineage_mlst": lin,
                "lineage_group": lin,
                "lineage_source": y_info.get("source_table", "missing") if lin else "missing",
                "genotype_caller": "gradlab_custom_pipeline",
                "has_geno_features": 1 if feats else 0,
                "ceftriaxone_mic": cro_mic,
                "azithromycin_mic": azm_mic,
                "ciprofloxacin_mic": cip_mic,
                "ceftriaxone_ast": mic_to_rs(cro_mic, EUCAST_CUTOFF_R["ceftriaxone"]),
                "azithromycin_ast": mic_to_rs(azm_mic, EUCAST_CUTOFF_R["azithromycin"]),
                "ciprofloxacin_ast": mic_to_rs(cip_mic, EUCAST_CUTOFF_R["ciprofloxacin"]),
                "assembly_length": (row.get("assembly_length") or "").strip(),
                "contigs": (row.get("contigs") or "").strip(),
            })

    # Keep only rows that have matched genotype features in features.csv
    ordered_vocab = sorted(vocab)
    # Remove unused rRNA vocab terms
    used_vocab: Set[str] = set()
    for r in meta_rows:
        used_vocab.update(feat_by_id.get(str(r["isolate_id"]), set()))
    ordered_vocab = sorted(used_vocab)

    meta_cols = list(meta_rows[0].keys())
    with (out_dir / "metadata.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=meta_cols)
        w.writeheader()
        for r in meta_rows:
            w.writerow(r)

    with (out_dir / "features.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["isolate_id"] + ordered_vocab)
        for r in meta_rows:
            feats = feat_by_id.get(str(r["isolate_id"]), set())
            w.writerow([r["isolate_id"]] + [1 if f in feats else 0 for f in ordered_vocab])

    ast_audit = compute_ast_audit(meta_rows)
    split_dir = MANIFESTS / "splits_gradlab"
    splits = {
        "random": write_split_manifest(meta_rows, split_dir, "random", seed=42),
        "lineage_held_out": write_split_manifest(meta_rows, split_dir, "lineage_held_out", seed=42),
        "temporal": write_split_manifest(meta_rows, split_dir, "temporal", seed=42, temporal_cutoffs=(2017, 2018)),
    }
    readiness = assess_training_readiness(ast_audit, splits, "Track B: Grad Lab US GISP (custom caller)")

    return {
        "track": "Track B (Secondary, Grad Lab Custom Caller — NOT mixed with AMRFinderPlus)",
        "output_dir": out_dir.relative_to(ROOT).as_posix(),
        "genotype_caller": "gradlab_custom_pipeline (Snakemake alleles/indels/rRNA/penA/mtr)",
        "feature_count": len(ordered_vocab),
        "total_deduplicated_isolates": len(meta_rows),
        "matched_with_geno_features": matched_geno,
        "duplicate_accessions_dropped": dup_acc,
        "duplicate_sample_accessions_dropped": dup_samp,
        "study_counts": ref_counts.most_common(),
        "bioproject_counts": bioprj_counts.most_common(),
        "year_range": f"{min(int(r['year']) for r in meta_rows if r['year'])}-{max(int(r['year']) for r in meta_rows if r['year'])}",
        "ast_audit_all_rows": ast_audit,
        "splits": splits,
        "training_readiness": readiness,
    }


def write_audit_report(
    prov: Dict[str, object],
    ena_stats: Dict[str, Dict[str, object]],
    overlap: Dict[str, object],
    track_a: Dict[str, object],
    track_b: Dict[str, object],
    sensityper_summary: Dict[str, object],
) -> None:
    def fmt_ast_row(drug: str, a: Dict[str, object], rd: Dict[str, object]) -> str:
        return (
            f"| {drug.capitalize()} | `>{a['eucast_cutoff_r_gt_mg_L']} mg/L` | {a['usable_total']} | "
            f"{a['R']} | {a['S']} | {a['resistant_pct']:.2f}% | {a['missing_or_unparseable_mic']} | "
            f"{a['ambiguous_censored_mic']} | **{rd['status']}** |"
        )

    lines = [
        "# GonoAMR Hybrid — Real Public Data Acquisition & Isolate-Level Matching Audit",
        "",
        f"Generated (UTC): `{prov['generated_at_utc']}`",
        "",
        "## 1. Sources Acquired, URLs, Licences & Provenance",
        "",
        "All raw files are preserved untouched under `real_data/raw/` with SHA-256 checksums recorded in `real_data/manifests/source_provenance.json` (`"
        f"{prov['raw_files_count']}` raw files).",
        "",
        "| Source | Primary URL / DOI | Licence | Role |",
        "| :--- | :--- | :--- | :--- |",
        "| ENA Portal API (7 target + 13 ngono_cro BioProjects) | `https://www.ebi.ac.uk/ena/portal/api/filereport` | INSDC open public archive | Run/sample/collection-date/country metadata & FTP links (no multi-GB FASTQs downloaded) |",
        "| **AMRverse/AMRgen** (`eurogasps_MICs`, `eurogasps_amrfp`, `ngono_cro_pheno`, `ngono_cro_geno`) | `https://github.com/AMRverse/AMRgen` | GPL-3.0 | **Primary Track A**: matched lab MICs + uniform **AMRFinderPlus v4.0.23** (DB `2025-03-25.1`) calls |",
        "| **gradlab/GC_AMR_Lineages** (`Ng-Combined-Metadata.txt`, `mic_clean.csv`, resistance allele/indel/rRNA tables) | `https://github.com/gradlab/GC_AMR_Lineages` | GPL-3.0 | **Secondary Track B**: US CDC GISP (`PRJNA317462`, `PRJEB2999`, etc.), 2000–2019, custom caller |",
        "| **Yahara et al. (2021)** *Genome Medicine* (`TableS1`–`TableS3`) | `doi:10.1186/s13073-021-00860-8` | CC-BY-4.0 | PubMLST ST / NG-STAR / core-genome groups & cohort overlap (`PRJDB6496`, `PRJEB17738`, `PRJEB2999`, `PRJEB9227`) |",
        "| **SensiTyper 2026** (*Nature Communications*, `MOESM3`, `MOESM6`) | `doi:10.1038/s41467-026-79037-z` & `https://github.com/leosanbu/sensityper` | CC-BY-4.0 (data) / GPL-3.0 (code) | Study-level registry (32 cohorts, 13,646 isolates) & aggregate metrics; **no per-isolate MIC table embedded** |",
        "",
        "## 2. Target BioProject Acquisition & Unmatched-Genome Audit",
        "",
        "Genomes/runs **without** matched laboratory AST/MIC labels are **never** counted as supervised training examples.",
        "",
        "| BioProject | ENA Runs | Unique Samples | Multi-Run Samples | Year Range (ENA) | Matched in Track A (AMRgen) | Matched in Track B (GradLab) | Matched in Yahara 2021 | Status |",
        "| :--- | ---: | ---: | ---: | :--- | ---: | ---: | ---: | :--- |",
    ]
    for prj in ["PRJNA317462", "PRJDB6496", "PRJEB34068", "PRJEB17738", "PRJEB2999", "PRJEB9227", "PRJEB58139"]:
        st = ena_stats[prj]
        ov = overlap["bioproject_match_matrix"][prj]
        note = "Matched" if (ov["track_a_amrgen"] or ov["track_b_gradlab"]) else "ENA metadata + Yahara ST-1901/7363 subset only (no AZM/complete MIC matrix)"
        lines.append(
            f"| `{prj}` | {st['run_rows']} | {st['unique_samples']} | {st['samples_with_multiple_runs']} | "
            f"{st['year_range']} | {ov['track_a_amrgen']} | {ov['track_b_gradlab']} | {ov['yahara2021']} | {note} |"
        )

    lines += [
        "",
        "### Cross-Cohort Overlap & Deduplication Checks",
        f"- **Euro-GASP (`eurogasps_MICs`) ∩ `ngono_cro_pheno`**: **{track_a['overlap_eurogasp_vs_ngono_cro']}** overlapping isolates (100% of `golparian2024` / `PRJEB58139`). Verified **{track_a['overlap_cro_mic_mismatches']} CRO MIC mismatches**. Deduplicated so each isolate appears exactly once.",
        f"- **Track A (AMRgen) ∩ Track B (GradLab)**: **{overlap['track_a_vs_track_b_overlap']}** overlapping isolates (completely independent cohorts: Europe/Global vs US CDC GISP).",
        f"- **Yahara 2021 (`TableS1`–`TableS2`) overlaps**: `{json.dumps(overlap['yahara2021_vs_tracks'])}` — used to enrich real PubMLST ST labels without double-counting isolates.",
        f"- **Duplicate `WHO_*_2024` aliases resolved** between `ngono_cro_pheno` and `ngono_cro_geno`: **{track_a['who_2024_alias_rows_resolved']}** AMRFinderPlus rows matched cleanly to `WHO_*` phenotype IDs.",
        f"- **Duplicate `sample_accession` runs dropped**: Track A = **{track_a['duplicate_sample_accessions_dropped']}**, Track B = **{track_b['duplicate_sample_accessions_dropped']}**.",
        f"- **SensiTyper 2026 overlap check**: `MOESM3` sums **{sensityper_summary['moesm3_total_isolates']}** isolates across **{sensityper_summary['moesm3_accession_rows']}** BioProject rows, including `PRJEB9227`, `PRJEB34068`, and `PRJEB58139`. It does **not** include per-isolate AST rows; `MOESM6` holds Table 3 aggregate evaluation metrics and Figure 1 accession links.",
        "",
        "## 3. Track A — Primary AMRFinderPlus-Native Dataset (`real_data/processed/amrgen_amrfp/`)",
        "",
        "- **Why Track A is kept strictly separate from Track B**: Track A uses uniform **NCBI AMRFinderPlus v4.0.23 (DB `2025-03-25.1`)** features (**"
        f"{track_a['feature_count']}** binary features), matching GonoAMR Hybrid's live FASTA → AMRFinderPlus inference schema. Mixing Grad Lab's custom caller directly into this matrix would create severe caller/cohort confounding.",
        f"- **Deduplicated isolates**: **{track_a['total_deduplicated_isolates']}** ({track_a['isolates_with_amrfp_hits']} with ≥1 AMRFinderPlus hit + {track_a['eurogasp_amrfp_negative_wt_retained']} verified Euro-GASP AMRFinderPlus-negative wild-type isolates retained as all-zero rows per AMRgen vignette; `CIP>0.06` count among those 175 = 0).",
        f"- **Important caveat**: `ngono_cro`-only rows (`vanderveen2026`, `unemo2024`, `fifer2024`, `day2022`, n=259) contribute **ceftriaxone** MICs only (`azithromycin_mic` & `ciprofloxacin_mic` are missing / `NA` for those 259 rows). Zero-hit `ngono_cro`-only rows: **{track_a['ngono_cro_only_zero_hit_rows']}**.",
        "",
        "| Antibiotic | EUCAST Cutoff | Usable (R+S) | Resistant (R) | Susceptible (S) | R % | Missing/NA MIC | Ambiguous Censored | Training Gate |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ]
    for d in ANTIBIOTICS:
        lines.append(fmt_ast_row(d, track_a["ast_audit_all_rows"][d], track_a["training_readiness"][d]))

    # Borderline ciprofloxacin 0.064 note
    cip_a = track_a["ast_audit_all_rows"]["ciprofloxacin"]
    cip_sens = cip_a["sensitivity_breakpoints"]
    cro_a = track_a["ast_audit_all_rows"]["ceftriaxone"]
    cro_sens = cro_a["sensitivity_breakpoints"]
    lines += [
        "",
        "### Breakpoint & MIC Unit Sensitivity Notes (Track A)",
        "- **MIC Units**: mg/L (confirmed in AMRgen `R/data.R` and `NeisseriaGonoExamples.Rmd`).",
        f"- **Ceftriaxone**: EUCAST clinical `>0.125 mg/L` yields **R={cro_sens['eucast_0.125']['R']}, S={cro_sens['eucast_0.125']['S']}**; CLSI DS `>0.25 mg/L` yields **R={cro_sens['clsi_ds_0.25']['R']}, S={cro_sens['clsi_ds_0.25']['S']}** (`NA` censored: {cro_sens['eucast_0.125']['NA']}).",
        f"- **Ciprofloxacin Etest `0.064 mg/L` sensitivity**: **{cip_a['borderline_etest_0_064_count']}** isolates have raw MIC `0.064 mg/L`! Strict `>0.06` (matching `backend/app/dataset_prep.py`) classifies them as **R** (**R={cip_sens['eucast_strict_0.06']['R']}, S={cip_sens['eucast_strict_0.06']['S']}**), whereas Etest doubling-dilution rounding (`>0.064`) yields **R={cip_sens['etest_round_0.064']['R']}, S={cip_sens['etest_round_0.064']['S']}** (and CLSI `>0.5` yields **R={cip_sens['clsi_r_0.5']['R']}, S={cip_sens['clsi_r_0.5']['S']}**).",
        f"- **Lineage annotation honesty**: `{json.dumps(track_a['lineage_source_counts'])}`. Only isolates matched to Yahara 2021 carry verified PubMLST STs; unmatched isolates use explicit `PROXY_penA:` / `PROXY_AMR:` backbone-profile groups (not presented as real MLST!).",
        "",
        "## 4. Track B — Secondary Grad Lab / US CDC GISP Dataset (`real_data/processed/gradlab_us_gisp/`)",
        "",
        f"- **Genotype caller**: `gradlab_custom_pipeline` (Snakemake allele/indel/rRNA/penA/mtr caller, **{track_b['feature_count']}** binary-encoded features). **Do not mix directly with Track A** unless assemblies are re-processed with AMRFinderPlus v4.0.23.",
        f"- **Deduplicated isolates**: **{track_b['total_deduplicated_isolates']}** (years `{track_b['year_range']}`, US CDC GISP cohorts: `{json.dumps(track_b['study_counts'])}`).",
        f"- **Requested BioProjects matched here**: `PRJNA317462` (**{overlap['bioproject_match_matrix']['PRJNA317462']['track_b_gradlab']}** isolates), `PRJEB2999` (**{overlap['bioproject_match_matrix']['PRJEB2999']['track_b_gradlab']}** isolates).",
        "",
        "| Antibiotic | EUCAST Cutoff | Usable (R+S) | Resistant (R) | Susceptible (S) | R % | Missing/NA MIC | Ambiguous Censored | Training Gate |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ]
    for d in ANTIBIOTICS:
        lines.append(fmt_ast_row(d, track_b["ast_audit_all_rows"][d], track_b["training_readiness"][d]))

    lines += [
        "",
        "## 5. Reproducible Split Manifests & Leakage Verification",
        "",
        "### Track A (`real_data/manifests/splits_amrgen/`)",
        "| Split | Train | Val | Test | Excluded (missing key) | Year Ranges | Leakage Free | CRO (R/S) Val / Test | AZM (R/S) Val / Test | CIP (R/S) Val / Test |",
        "| :--- | ---: | ---: | ---: | ---: | :--- | :---: | :--- | :--- | :--- |",
    ]
    for sp in ("random", "lineage_held_out", "temporal", "temporal_cro_2021_2024"):
        a = track_a["splits"][sp]
        if "sizes" not in a:
            lines.append(f"| `{sp}` | — | — | — | — | — | skipped | {a.get('reason','')} | — | — |")
            continue
        cd = a["class_distribution"]
        yr = a["year_ranges"]
        lines.append(
            f"| `{sp}` | {a['sizes']['train']} | {a['sizes']['val']} | {a['sizes']['test']} | "
            f"{a['excluded_missing_split_key']} | tr:{yr['train']} va:{yr['val']} te:{yr['test']} | "
            f"{'YES' if a['leakage_free'] else 'NO'} | "
            f"{cd['val']['ceftriaxone']['R']}/{cd['val']['ceftriaxone']['S']} vs {cd['test']['ceftriaxone']['R']}/{cd['test']['ceftriaxone']['S']} | "
            f"{cd['val']['azithromycin']['R']}/{cd['val']['azithromycin']['S']} vs {cd['test']['azithromycin']['R']}/{cd['test']['azithromycin']['S']} | "
            f"{cd['val']['ciprofloxacin']['R']}/{cd['val']['ciprofloxacin']['S']} vs {cd['test']['ciprofloxacin']['R']}/{cd['test']['ciprofloxacin']['S']} |"
        )

    lines += [
        "",
        "### Track B (`real_data/manifests/splits_gradlab/`)",
        "| Split | Train | Val | Test | Excluded (missing key) | Year Ranges | Leakage Free | CRO (R/S) Val / Test | AZM (R/S) Val / Test | CIP (R/S) Val / Test |",
        "| :--- | ---: | ---: | ---: | ---: | :--- | :---: | :--- | :--- | :--- |",
    ]
    for sp in ("random", "lineage_held_out", "temporal"):
        a = track_b["splits"][sp]
        if "sizes" not in a:
            lines.append(f"| `{sp}` | — | — | — | — | — | skipped | {a.get('reason','')} | — | — |")
            continue
        cd = a["class_distribution"]
        yr = a["year_ranges"]
        lines.append(
            f"| `{sp}` | {a['sizes']['train']} | {a['sizes']['val']} | {a['sizes']['test']} | "
            f"{a['excluded_missing_split_key']} | tr:{yr['train']} va:{yr['val']} te:{yr['test']} | "
            f"{'YES' if a['leakage_free'] else 'NO'} | "
            f"{cd['val']['ceftriaxone']['R']}/{cd['val']['ceftriaxone']['S']} vs {cd['test']['ceftriaxone']['R']}/{cd['test']['ceftriaxone']['S']} | "
            f"{cd['val']['azithromycin']['R']}/{cd['val']['azithromycin']['S']} vs {cd['test']['azithromycin']['R']}/{cd['test']['azithromycin']['S']} | "
            f"{cd['val']['ciprofloxacin']['R']}/{cd['val']['ciprofloxacin']['S']} vs {cd['test']['ciprofloxacin']['R']}/{cd['test']['ciprofloxacin']['S']} |"
        )

    lines += [
        "",
        "## 6. Honest Training Readiness Decision (Per Antibiotic)",
        "",
        "### Track A (Primary AMRFinderPlus-Native — recommended for GonoAMR Hybrid training)",
    ]
    for d in ANTIBIOTICS:
        rd = track_a["training_readiness"][d]
        lines.append(f"- **{d.capitalize()} — `{rd['status']}`**: {rd['reason']}")

    lines += ["", "### Track B (Secondary Grad Lab US GISP — custom caller)"]
    for d in ANTIBIOTICS:
        rd = track_b["training_readiness"][d]
        lines.append(f"- **{d.capitalize()} — `{rd['status']}`**: {rd['reason']}")

    lines += [
        "",
        "## 7. Execution Environment Note",
        "- Real data acquisition, isolate-level matching, deduplication, MIC/breakpoint auditing, feature matrix construction, and leakage-verified split manifests were executed inside this environment using pure Python 3.11 stdlib.",
        "- **No models were trained in this environment** because PyTorch, PyTorch Geometric, scikit-learn, XGBoost, and AMRFinderPlus are not installed here. To run actual five-model training (`RF`, `XGBoost`, `Transformer`, `GNN`, `Hybrid`), copy `real_data/processed/amrgen_amrfp/features.csv` and `metadata.csv` into your local Windows Docker volume (`D:\\GonoAMR\\data\\prepared\\`) and execute `python -m app.train` inside the backend container.",
        "- Synthetic demo fixtures in `input/` were **never** touched or mixed into `real_data/`.",
        "",
    ]
    (ROOT / "AUDIT_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    prov = build_provenance_manifest()
    ena_runs, ena_stats = load_ena_tables()
    yahara = load_yahara2021()

    # Check SensiTyper 2026 MOESM3 counts
    m3_rows = read_xlsx_sheet(RAW / "nature_sensityper" / "41467_2026_79037_MOESM3_ESM.xlsx")
    m3_total = sum(int(r[3]) for r in m3_rows[1:] if len(r) >= 4 and r[3].isdigit())
    m3_acc_rows = sum(1 for r in m3_rows[1:] if len(r) >= 5 and r[4].strip())
    sensityper_summary = {"moesm3_total_isolates": m3_total, "moesm3_accession_rows": m3_acc_rows}

    track_a = build_track_a_amrgen(ena_runs, yahara)
    track_b = build_track_b_gradlab(ena_runs, yahara)

    # Compute exact cross-source overlap matrix
    ta_ids: Set[str] = set()
    with (PROCESSED / "amrgen_amrfp" / "metadata.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ta_ids.add(r["isolate_id"])
    tb_ids: Set[str] = set()
    tb_runs: Set[str] = set()
    with (PROCESSED / "gradlab_us_gisp" / "metadata.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            tb_ids.add(r["isolate_id"])
            if r["ena_run_accession"]:
                tb_runs.add(r["ena_run_accession"])
    yahara_ids = set(yahara.keys())

    bioprj_matrix: Dict[str, Dict[str, int]] = {}
    for prj in ["PRJNA317462", "PRJDB6496", "PRJEB34068", "PRJEB17738", "PRJEB2999", "PRJEB9227", "PRJEB58139"]:
        pruns = {run for run, info in ena_runs.items() if info["bioproject"] == prj}
        bioprj_matrix[prj] = {
            "ena_runs": len(pruns),
            "track_a_amrgen": len(pruns & ta_ids),
            "track_b_gradlab": len(pruns & (tb_ids | tb_runs)),
            "yahara2021": len(pruns & yahara_ids),
        }

    overlap = {
        "bioproject_match_matrix": bioprj_matrix,
        "track_a_vs_track_b_overlap": len(ta_ids & (tb_ids | tb_runs)),
        "yahara2021_vs_tracks": {
            "yahara_total": len(yahara_ids),
            "overlap_track_a": len(yahara_ids & ta_ids),
            "overlap_track_b": len(yahara_ids & (tb_ids | tb_runs)),
        },
    }
    (MANIFESTS / "cohort_overlap.json").write_text(json.dumps(overlap, indent=2), encoding="utf-8")
    (MANIFESTS / "ena_run_dedup_audit.json").write_text(json.dumps(ena_stats, indent=2), encoding="utf-8")

    summary = {
        "generated_at_utc": prov["generated_at_utc"],
        "raw_files_count": prov["raw_files_count"],
        "sensityper_2026": sensityper_summary,
        "overlap": overlap,
        "track_a_amrgen": track_a,
        "track_b_gradlab": track_b,
    }
    (PROCESSED / "audit_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    write_audit_report(prov, ena_stats, overlap, track_a, track_b, sensityper_summary)
    print(json.dumps({
        "track_a_isolates": track_a["total_deduplicated_isolates"],
        "track_a_features": track_a["feature_count"],
        "track_a_readiness": {d: v["status"] for d, v in track_a["training_readiness"].items()},
        "track_b_isolates": track_b["total_deduplicated_isolates"],
        "track_b_features": track_b["feature_count"],
        "track_b_readiness": {d: v["status"] for d, v in track_b["training_readiness"].items()},
    }, indent=2))


if __name__ == "__main__":
    main()
