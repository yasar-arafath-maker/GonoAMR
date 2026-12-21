"""Curated biological + training-only co-occurrence gene-mutation graph builder."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np

CURATED_GENE_EDGES: List[Tuple[str, str, str]] = [
    ("pena", "mtrr", "MDR beta-lactam efflux/target synergy"),
    ("mtrr", "mtrcde", "Transcriptional derepression"),
    ("mtrr", "mtrd", "Transcriptional derepression"),
    ("mtrr", "mtrc", "Transcriptional derepression"),
    ("mtrcde", "porb", "Efflux/influx epistatic interaction"),
    ("mtrd", "porb", "Efflux/influx epistatic interaction"),
    ("mtrc", "porb", "Efflux/influx epistatic interaction"),
    ("pena", "pona", "Dual PBP adaptation"),
    ("pena", "porb", "Target + porin permeability interaction"),
    ("pena", "blatem", "Co-occurring plasmid/chromosomal beta-lactam resistance"),
    ("blai", "blatem", "Beta-lactamase regulatory locus"),
    ("23s", "ermb", "rRNA methylation / target overlap"),
    ("23s", "ermc", "rRNA methylation / target overlap"),
    ("23s", "ermf", "rRNA methylation / target overlap"),
    ("23s", "rpld", "50S ribosomal subunit co-adaptation"),
    ("23s", "rplv", "50S ribosomal subunit co-adaptation"),
    ("gyra", "parc", "Sequential QRDR fluoroquinolone co-selection"),
    ("gyra", "gyrb", "DNA gyrase subunit interaction"),
    ("gyra", "pare", "DNA gyrase / topoisomerase IV fluoroquinolone interaction"),
    ("gyrb", "porb", "Accessory permeability modifier"),
]

SAME_LOCUS_COUPLING_STEMS = {"pena", "mtrr", "porb", "gyra", "parc", "23s", "blatem", "folp", "rpob"}


def _gene_stem(feature_name: str) -> str:
    """Normalize gene/mutation names to canonical biological locus stems (strips parentheses so erm(B) -> ermb)."""
    raw = feature_name.split(":")[0].lower()
    raw = raw.replace("rrna", "")
    for ch in ("_", "-", "(", ")", "[", "]", " "):
        raw = raw.replace(ch, "")
    if raw == "pbp2" or raw.startswith("pbp2"):
        return "pena"
    for known in (
        "pena", "pona", "porb", "mtrr", "mtrcde", "mtrd", "mtrc",
        "23s", "rpld", "rplv", "ermb", "ermc", "ermf",
        "gyra", "parc", "gyrb", "pare", "blatem", "blai", "folp", "rpob",
    ):
        if raw.startswith(known):
            return known
    return raw


def build_graph_structure(
    feature_names: List[str],
    x_train: np.ndarray,
    mode: str = "merged",
    cooccurrence_threshold: float = 0.25,
) -> Dict[str, object]:
    """
    Build undirected edge_index [src_list, dst_list] and metadata strictly from
    curated knowledge and the TRAINING matrix to avoid test-set leakage.
    """
    n_nodes = len(feature_names)
    stems = [_gene_stem(fn) for fn in feature_names]
    edge_map: Dict[Tuple[int, int], Dict[str, object]] = {}

    if mode in ("curated", "merged"):
        for i in range(n_nodes):
            for j in range(i + 1, n_nodes):
                matched = False
                for a, b, rel in CURATED_GENE_EDGES:
                    if (stems[i] == a and stems[j] == b) or (stems[i] == b and stems[j] == a):
                        meta = {
                            "source": feature_names[i],
                            "target": feature_names[j],
                            "edgeType": "curated",
                            "relationship": rel,
                            "weight": 1.0,
                        }
                        edge_map[(i, j)] = meta
                        edge_map[(j, i)] = {**meta, "source": feature_names[j], "target": feature_names[i]}
                        matched = True
                        break
                if not matched and stems[i] == stems[j] and stems[i] in SAME_LOCUS_COUPLING_STEMS:
                    meta = {
                        "source": feature_names[i],
                        "target": feature_names[j],
                        "edgeType": "curated",
                        "relationship": f"Same-locus allelic interaction ({stems[i]})",
                        "weight": 0.75,
                    }
                    edge_map[(i, j)] = meta
                    edge_map[(j, i)] = {**meta, "source": feature_names[j], "target": feature_names[i]}

    if mode in ("cooccurrence", "merged") and x_train.shape[0] > 5:
        std = x_train.std(axis=0)
        valid = std > 1e-8
        normed = np.zeros_like(x_train, dtype=np.float32)
        normed[:, valid] = (x_train[:, valid] - x_train[:, valid].mean(axis=0)) / std[valid]
        corr = np.abs((normed.T @ normed) / float(x_train.shape[0]))
        for i in range(n_nodes):
            for j in range(i + 1, n_nodes):
                c_val = float(corr[i, j])
                if np.isfinite(c_val) and c_val >= cooccurrence_threshold:
                    if (i, j) in edge_map:
                        edge_map[(i, j)]["edgeType"] = "merged"
                        edge_map[(i, j)]["weight"] = round(c_val, 4)
                        edge_map[(j, i)]["edgeType"] = "merged"
                        edge_map[(j, i)]["weight"] = round(c_val, 4)
                    else:
                        meta = {
                            "source": feature_names[i],
                            "target": feature_names[j],
                            "edgeType": "cooccurrence",
                            "relationship": "Training-split co-occurrence",
                            "weight": round(c_val, 4),
                        }
                        edge_map[(i, j)] = meta
                        edge_map[(j, i)] = {**meta, "source": feature_names[j], "target": feature_names[i]}

    # Self-loops for message passing stability (not emitted as UI graph edges)
    src: List[int] = []
    dst: List[int] = []
    for (i, j) in sorted(edge_map.keys()):
        src.append(i)
        dst.append(j)
    for i in range(n_nodes):
        src.append(i)
        dst.append(i)

    undirected_meta = [
        meta for (i, j), meta in sorted(edge_map.items()) if i < j
    ]

    return {
        "mode": mode,
        "nodes": feature_names,
        "edgeIndex": [src, dst],
        "edgeCountDirectedWithSelfLoops": len(src),
        "edges": undirected_meta,
    }


def save_graph_artifact(graph_data: Dict[str, object], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(graph_data, indent=2), encoding="utf-8")


def load_graph_artifact(path: Path) -> Dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))
