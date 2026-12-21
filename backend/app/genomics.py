"""Genomic preprocessing using Biopython and NCBI AMRFinderPlus."""
from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from Bio import SeqIO

from .schemas import AntibioticId, GenomicDeterminant, QualityCheckItem, ValidationResponse

IUPAC_DNA = set("ACGTRYSWKMBDHVN")
CANONICAL_DNA = set("ACGT")

# All keywords strictly lowercase so gene symbol lookup is case-insensitive.
ANTIBIOTIC_KEYWORDS: Dict[AntibioticId, List[str]] = {
    "ceftriaxone": ["pena", "pbp2", "pona", "porb", "mtrr", "mtrc", "mtrd", "mtre", "blatem", "pilq"],
    "azithromycin": ["23s", "mtrr", "mtrc", "mtrd", "mtre", "rpld", "rplv", "ermb", "ermc", "ermf", "mefa"],
    "ciprofloxacin": ["gyra", "parc", "gyrb", "norm", "pare"],
}


def compute_n50_l50(lengths: List[int]) -> Tuple[int, int]:
    """Compute standard contig assembly N50 and L50 metrics."""
    ordered = sorted((x for x in lengths if x > 0), reverse=True)
    if not ordered:
        return 0, 0
    half = sum(ordered) / 2.0
    acc = 0
    for idx, length in enumerate(ordered, start=1):
        acc += length
        if acc >= half:
            return length, idx
    return ordered[-1], len(ordered)


def normalize_element_symbol(symbol: str) -> str:
    """Canonical AMRFinderPlus v4 Element symbol key matching Track A features.csv (e.g. 'gyrA_S91F', 'erm(B)', 'tet(M)')."""
    return re.sub(r"\s+", "_", symbol.strip()) or "unknown"


def normalize_feature_key(gene: str, variant: str) -> str:
    """Create a canonical deterministic feature key compatible across train & infer."""
    clean_gene = re.sub(r"\s+", "_", gene.strip()) or "unknown"
    clean_var = re.sub(r"\s+", "_", variant.strip())
    if not clean_var or clean_var.lower() == clean_gene.lower():
        return clean_gene
    return f"{clean_gene}:{clean_var}"


def map_gene_to_antibiotics(gene: str, subclass: str = "") -> List[AntibioticId]:
    """Map an AMRFinderPlus gene/point-mutation record to the three target drugs."""
    g_low = gene.lower()
    sub_low = subclass.lower()
    drugs: List[AntibioticId] = []

    if any(k in g_low for k in ANTIBIOTIC_KEYWORDS["ceftriaxone"]) or "ceftriaxone" in sub_low or "cephalosporin" in sub_low:
        drugs.append("ceftriaxone")
    if any(k in g_low for k in ANTIBIOTIC_KEYWORDS["azithromycin"]) or "azithromycin" in sub_low or "macrolide" in sub_low:
        drugs.append("azithromycin")
    if any(k in g_low for k in ANTIBIOTIC_KEYWORDS["ciprofloxacin"]) or "ciprofloxacin" in sub_low or "quinolone" in sub_low or "fluoroquinolone" in sub_low:
        drugs.append("ciprofloxacin")
    return drugs


def validate_fasta_bytes(file_name: str, data: bytes) -> ValidationResponse:
    """Validate nucleotide FASTA using Biopython and compute N. gonorrhoeae QC gates."""
    if not data or not data.strip():
        raise ValueError("FASTA file is empty.")
    text = data.decode("utf-8", errors="replace").lstrip()
    if not text.startswith(">"):
        raise ValueError("Invalid FASTA format: content must start with a '>' header line.")

    records = list(SeqIO.parse(io.StringIO(text), "fasta"))
    if not records:
        raise ValueError("No valid FASTA records could be parsed.")

    lengths = [len(rec.seq) for rec in records]
    total_bp = sum(lengths)
    if total_bp == 0:
        raise ValueError("FASTA headers were found, but all sequences are empty.")

    gc_count = 0
    canonical_count = 0
    amb_count = 0
    invalid_count = 0
    for rec in records:
        seq_str = str(rec.seq).upper()
        for ch in seq_str:
            if ch in ("G", "C"):
                gc_count += 1
                canonical_count += 1
            elif ch in ("A", "T"):
                canonical_count += 1
            elif ch in IUPAC_DNA:
                amb_count += 1
            else:
                invalid_count += 1

    gc_pct = (gc_count / total_bp * 100.0) if total_bp else 0.0
    amb_pct = (amb_count / total_bp * 100.0) if total_bp else 0.0
    canonical_pct = (canonical_count / total_bp * 100.0) if total_bp else 0.0
    n50, l50 = compute_n50_l50(lengths)

    checks = [
        QualityCheckItem(
            id="alphabet",
            label="Nucleotide Alphabet Integrity",
            value=f"{canonical_pct:.2f}% canonical",
            expected="100% IUPAC DNA (0 invalid)",
            status="pass" if invalid_count == 0 else ("warn" if invalid_count <= 20 else "fail"),
            detail=(
                "All characters conform to IUPAC nucleotide encoding."
                if invalid_count == 0
                else f"{invalid_count} non-IUPAC character(s) found; verify nucleotide FASTA."
            ),
        ),
        QualityCheckItem(
            id="genome_size",
            label="Assembly Length (N. gonorrhoeae)",
            value=f"{total_bp / 1e6:.4f} Mb ({total_bp:,} bp)",
            expected="1.90–2.50 Mb",
            status="pass" if 1_900_000 <= total_bp <= 2_500_000 else ("warn" if total_bp >= 1_000_000 else "fail"),
            detail="Reference N. gonorrhoeae genome length is ~2.15–2.25 Mb.",
        ),
        QualityCheckItem(
            id="gc_content",
            label="GC Content",
            value=f"{gc_pct:.2f}%",
            expected="50.0–55.0%",
            status="pass" if 50.0 <= gc_pct <= 55.0 else ("warn" if 46.0 <= gc_pct <= 58.0 else "fail"),
            detail="Typical N. gonorrhoeae GC content is ~52.5%.",
        ),
        QualityCheckItem(
            id="ambiguous",
            label="Ambiguous Bases (N / IUPAC)",
            value=f"{amb_pct:.2f}% ({amb_count:,} bp)",
            expected="<= 1.0%",
            status="pass" if amb_pct <= 1.0 else ("warn" if amb_pct <= 5.0 else "fail"),
            detail="Elevated ambiguous bases degrade allele calling quality.",
        ),
        QualityCheckItem(
            id="contigs",
            label="Contig Count",
            value=f"{len(records)} contigs · N50 {n50:,} bp",
            expected="<= 200 contigs",
            status="pass" if len(records) <= 200 else ("warn" if len(records) <= 500 else "fail"),
            detail=f"L50 = {l50}. Fragmented assemblies may interrupt resistance genes.",
        ),
    ]

    overall = "fail" if any(c.status == "fail" for c in checks) else ("warn" if any(c.status == "warn" for c in checks) else "pass")

    return ValidationResponse(
        fileName=file_name,
        contigCount=len(records),
        totalLengthBp=total_bp,
        gcPercent=round(gc_pct, 4),
        n50=n50,
        l50=l50,
        ambiguousPercent=round(amb_pct, 4),
        invalidCharCount=invalid_count,
        canonicalDnaPercent=round(canonical_pct, 4),
        sha256=hashlib.sha256(data).hexdigest(),
        overallStatus=overall,
        checks=checks,
        speciesConfirmed=None,
        speciesNote="Plug in Mash or Kraken2 taxonomic sketch verification for definitive species confirmation.",
    )


def amrfinder_available() -> bool:
    return shutil.which("amrfinder") is not None


def get_amrfinder_db_path() -> Optional[str]:
    """Return configured AMRFINDER_DB directory path if set and non-empty."""
    raw = os.getenv("AMRFINDER_DB", "").strip()
    return raw if raw else None


def build_amrfinder_db_args(db_path: Optional[str] = None) -> List[str]:
    """Build optional `--database <path>` CLI flags when a populated DB directory exists.

    Handles both direct version directories and root directories populated by
    `amrfinder_update -d <dir>` (which contain a `latest/` pointer subdirectory).
    Returns [] when the path is unset, missing, or an empty bind-mount folder.
    """
    target = (db_path if db_path is not None else get_amrfinder_db_path()) or ""
    if not target:
        return []
    root = Path(target)
    if not root.exists() or not root.is_dir():
        return []
    latest = root / "latest"
    if latest.exists() and latest.is_dir():
        return ["--database", str(latest)]
    if any(root.iterdir()):
        return ["--database", str(root)]
    return []


def get_amrfinder_version() -> Optional[str]:
    if not amrfinder_available():
        return None
    try:
        proc = subprocess.run(["amrfinder", "--version"], capture_output=True, text=True, timeout=10, check=True)
        return proc.stdout.strip() or proc.stderr.strip() or None
    except Exception:
        return None


def parse_amrfinder_tsv(
    tsv_text: str,
    allowed_vocab: Optional[set[str]] = None,
    keep_all_elements: bool = False,
) -> List[GenomicDeterminant]:
    """Parse an NCBI AMRFinderPlus TSV output string into typed determinants.

    Uses the canonical AMRFinderPlus v4 ``Element symbol`` directly as ``featureKey``
    when that column is present so live inference matches Track A ``features.csv``
    1:1 (e.g. ``gyrA_S91F``, ``penA_A501V``, ``erm(B)``, ``tet(M)``, ``folP_R228S``).
    Falls back to legacy ``Gene symbol:Sequence name`` only for v3-style TSVs that
    lack an ``Element symbol`` column.
    """
    lines = [ln for ln in tsv_text.splitlines() if ln.strip()]
    if len(lines) <= 1:
        return []

    headers = [h.strip() for h in lines[0].split("\t")]
    idx = {name: i for i, name in enumerate(headers)}
    has_element_symbol_col = "Element symbol" in idx

    def get_col(cols: List[str], name: str, default: str = "") -> str:
        pos = idx.get(name)
        if pos is None or pos >= len(cols):
            return default
        return cols[pos].strip()

    def parse_float(val: str) -> Optional[float]:
        try:
            return float(val) if val and val.upper() != "NA" else None
        except ValueError:
            return None

    def parse_int(val: str) -> Optional[int]:
        try:
            return int(val) if val and val.upper() != "NA" else None
        except ValueError:
            return None

    determinants: List[GenomicDeterminant] = []
    for line in lines[1:]:
        cols = line.split("\t")
        elem_sym = get_col(cols, "Element symbol")
        gene_sym = get_col(cols, "Gene symbol")
        gene = elem_sym or gene_sym
        if not gene:
            continue
        seq_name = get_col(cols, "Sequence name") or get_col(cols, "Element name")
        subclass = get_col(cols, "Subclass")
        method = get_col(cols, "Method", "AMRFinderPlus")
        element_type = get_col(cols, "Element type") or get_col(cols, "Element Type") or None
        element_subtype = get_col(cols, "Element subtype") or get_col(cols, "Subtype") or None
        variant = seq_name or gene

        if has_element_symbol_col and elem_sym:
            feature_key = normalize_element_symbol(elem_sym)
        else:
            feature_key = normalize_feature_key(gene, variant)

        drugs = map_gene_to_antibiotics(gene, subclass)
        in_vocab = allowed_vocab is not None and (
            feature_key in allowed_vocab or normalize_element_symbol(gene) in allowed_vocab
        )
        if not drugs and not keep_all_elements and not in_vocab:
            continue

        determinants.append(
            GenomicDeterminant(
                gene=gene,
                variant=variant,
                antibiotics=drugs,
                method=method,
                elementType=element_type,
                elementSubtype=element_subtype,
                coverage=parse_float(get_col(cols, "% Coverage of reference sequence") or get_col(cols, "% Coverage of reference")),
                identity=parse_float(get_col(cols, "% Identity to reference sequence") or get_col(cols, "% Identity to reference")),
                contig=get_col(cols, "Contig id") or None,
                start=parse_int(get_col(cols, "Start")),
                end=parse_int(get_col(cols, "Stop")),
                featureKey=feature_key,
            )
        )
    return determinants


def run_amrfinder_update(timeout_sec: int = 300, db_path: Optional[str] = None) -> str:
    """Update local NCBI AMRFinderPlus database (`amrfinder -u`) and return status output."""
    if not amrfinder_available():
        raise RuntimeError(
            "AMRFinderPlus CLI ('amrfinder') is not installed or not in PATH. "
            "On Linux/WSL2/conda: `conda install -c bioconda -c conda-forge ncbi-amrfinderplus`."
        )
    target = (db_path if db_path is not None else get_amrfinder_db_path()) or ""
    cmd = ["amrfinder", "-u"]
    if target:
        Path(target).mkdir(parents=True, exist_ok=True)
        cmd = ["amrfinder_update", "-d", target] if shutil.which("amrfinder_update") else ["amrfinder", "-u"]
    try:
        proc = subprocess.run(
            cmd,
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        return (proc.stdout or proc.stderr or "AMRFinderPlus database updated.").strip()
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"AMRFinderPlus database update timed out after {timeout_sec}s.") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or str(exc)).strip()
        raise RuntimeError(f"AMRFinderPlus database update failed: {detail}") from exc


def run_amrfinderplus(
    fasta_bytes: bytes,
    organism: str = "Neisseria_gonorrhoeae",
    timeout_sec: int = 300,
    allowed_vocab: Optional[set[str]] = None,
    keep_all_elements: bool = False,
) -> List[GenomicDeterminant]:
    """Execute NCBI AMRFinderPlus on an assembly FASTA and return parsed determinants."""
    if not amrfinder_available():
        raise RuntimeError(
            "AMRFinderPlus CLI ('amrfinder') is not installed or not in PATH. "
            "On Linux/WSL2/conda: `conda install -c bioconda -c conda-forge ncbi-amrfinderplus` then `amrfinder -u`."
        )

    with tempfile.TemporaryDirectory() as tmpdir:
        fasta_path = Path(tmpdir) / "isolate.fasta"
        out_path = Path(tmpdir) / "amrfinder_out.tsv"
        fasta_path.write_bytes(fasta_bytes)

        db_path = get_amrfinder_db_path()
        db_args = build_amrfinder_db_args(db_path)
        if db_path and not db_args:
            raise RuntimeError(
                f"AMRFINDER_DB is set to '{db_path}', but that directory is missing or empty. "
                f"Download the database first: `amrfinder_update -d {db_path}`."
            )

        cmd = [
            "amrfinder",
            "--nucleotide",
            str(fasta_path),
            "--organism",
            organism,
            "--plus",
            *db_args,
            "--output",
            str(out_path),
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=timeout_sec)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"AMRFinderPlus timed out after {timeout_sec}s.") from exc
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or exc.stdout or str(exc)).strip()
            raise RuntimeError(f"AMRFinderPlus execution failed (exit {exc.returncode}): {detail}") from exc

        if not out_path.exists():
            raise RuntimeError("AMRFinderPlus exited with 0 but did not write output TSV file.")
        tsv_text = out_path.read_text(encoding="utf-8", errors="replace")
        return parse_amrfinder_tsv(tsv_text, allowed_vocab=allowed_vocab, keep_all_elements=keep_all_elements)


def determinants_to_feature_vector(
    determinants: List[GenomicDeterminant],
    feature_vocabulary: Optional[List[str]] = None,
) -> Tuple[Dict[str, float], List[str]]:
    """
    Encode AMRFinderPlus determinants into a binary presence/absence vector aligned
    to ``feature_vocabulary``. Matches canonical ``featureKey`` directly, and when
    ``feature_vocabulary`` uses AMRFinderPlus v4 Element symbols also matches exact
    ``normalize_element_symbol(d.gene)`` values. Reports out-of-vocabulary markers.
    """
    present_keys: set[str] = set()
    vocab_set = set(feature_vocabulary) if feature_vocabulary is not None else None
    for d in determinants:
        fk = d.featureKey or normalize_feature_key(d.gene, d.variant)
        elem = normalize_element_symbol(d.gene)
        if vocab_set is not None and fk not in vocab_set and elem in vocab_set:
            present_keys.add(elem)
        else:
            present_keys.add(fk)

    if feature_vocabulary is None or vocab_set is None:
        return {k: 1.0 for k in sorted(present_keys)}, []

    vector = {feat: (1.0 if feat in present_keys else 0.0) for feat in feature_vocabulary}
    oov = sorted(present_keys - vocab_set)
    return vector, oov
