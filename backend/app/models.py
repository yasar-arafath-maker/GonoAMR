"""PyTorch Transformer, PyTorch Geometric GNN, Standalone Baselines & Hybrid Fusion Models."""
from __future__ import annotations

from typing import Optional, Tuple
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch_geometric.nn import GATConv, GCNConv, SAGEConv


class FeatureTransformerEncoder(nn.Module):
    """Contextual Transformer encoder over tokenized genomic resistance determinants."""

    def __init__(
        self,
        num_features: int,
        d_model: int = 128,
        nhead: int = 4,
        num_layers: int = 3,
        dropout: float = 0.2,
    ):
        super().__init__()
        self.num_features = num_features
        self.d_model = d_model
        # Ensure d_model is divisible by nhead
        if d_model % nhead != 0:
            raise ValueError(f"transformerDim ({d_model}) must be divisible by transformerHeads ({nhead}).")

        self.feature_id_embed = nn.Embedding(num_features, d_model)
        self.value_proj = nn.Linear(1, d_model)
        self.layers = nn.ModuleList(
            [
                nn.ModuleDict(
                    {
                        "attn": nn.MultiheadAttention(d_model, nhead, dropout=dropout, batch_first=True),
                        "norm1": nn.LayerNorm(d_model),
                        "ffn": nn.Sequential(
                            nn.Linear(d_model, d_model * 2),
                            nn.GELU(),
                            nn.Dropout(dropout),
                            nn.Linear(d_model * 2, d_model),
                            nn.Dropout(dropout),
                        ),
                        "norm2": nn.LayerNorm(d_model),
                        "drop": nn.Dropout(dropout),
                    }
                )
                for _ in range(num_layers)
            ]
        )
        self.norm = nn.LayerNorm(d_model)

    def forward(
        self,
        x: torch.Tensor,
        return_attention: bool = False,
    ) -> Tuple[torch.Tensor, Optional[torch.Tensor]]:
        # x: [B, F]
        bsz, n_feat = x.shape
        ids = torch.arange(n_feat, device=x.device).unsqueeze(0).expand(bsz, -1)
        h = self.feature_id_embed(ids) + self.value_proj(x.unsqueeze(-1))

        last_attn: Optional[torch.Tensor] = None
        for layer in self.layers:
            attn_out, attn_weights = layer["attn"](
                h, h, h, need_weights=return_attention, average_attn_weights=True
            )
            h = layer["norm1"](h + layer["drop"](attn_out))
            h = layer["norm2"](h + layer["ffn"](h))
            if return_attention:
                last_attn = attn_weights

        pooled = self.norm(h.mean(dim=1))
        return pooled, last_attn


class GenomicGNNEncoder(nn.Module):
    """Relational GNN over the gene-mutation graph (GCN, GAT, or GraphSAGE)."""

    def __init__(
        self,
        hidden_dim: int = 128,
        num_layers: int = 2,
        arch: str = "GAT",
        dropout: float = 0.2,
        num_features: Optional[int] = None,
    ):
        super().__init__()
        self.arch = arch
        self.hidden_dim = hidden_dim
        self.num_features = num_features
        self.input_proj = nn.Linear(1, hidden_dim)
        # Learnable node-identity embedding so distinct AMR loci (e.g. gyrA_S91F vs 23S_A2059G)
        # do not collapse to identical initial vectors when their binary activation is 0/1.
        self.node_id_embed = nn.Embedding(num_features, hidden_dim) if num_features is not None and num_features > 0 else None
        self.dropout = dropout
        self.convs = nn.ModuleList()
        for _ in range(num_layers):
            if arch == "GCN":
                self.convs.append(GCNConv(hidden_dim, hidden_dim))
            elif arch == "GraphSAGE":
                self.convs.append(SAGEConv(hidden_dim, hidden_dim))
            else:
                self.convs.append(GATConv(hidden_dim, hidden_dim, heads=1, concat=False))
        self.norm = nn.LayerNorm(hidden_dim)

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        # Batched disjoint-graph execution for fast PyG message passing
        bsz, n_nodes = x.shape
        h = self.input_proj(x.reshape(bsz * n_nodes, 1))
        if self.node_id_embed is not None:
            if n_nodes > self.node_id_embed.num_embeddings:
                raise ValueError(
                    f"Input has {n_nodes} graph nodes, exceeding node_id_embed size ({self.node_id_embed.num_embeddings})."
                )
            node_ids = torch.arange(n_nodes, device=x.device).unsqueeze(0).expand(bsz, -1).reshape(-1)
            h = h + self.node_id_embed(node_ids)
        offsets = (torch.arange(bsz, device=x.device) * n_nodes).view(bsz, 1, 1)
        batched_edge_index = (edge_index.unsqueeze(0) + offsets).permute(1, 0, 2).reshape(2, -1)

        for conv in self.convs:
            h = conv(h, batched_edge_index)
            h = F.gelu(h)
            h = F.dropout(h, p=self.dropout, training=self.training)

        h = h.view(bsz, n_nodes, self.hidden_dim)
        return self.norm(h.mean(dim=1))


def _make_head(in_dim: int, num_drugs: int, dropout: float) -> nn.Sequential:
    mid = max(16, in_dim // 2)
    return nn.Sequential(
        nn.Linear(in_dim, mid),
        nn.GELU(),
        nn.Dropout(dropout),
        nn.Linear(mid, num_drugs),
    )


class TransformerOnlyClassifier(nn.Module):
    """Standalone multi-antibiotic Transformer ablation model."""

    def __init__(
        self,
        num_features: int,
        num_drugs: int = 3,
        d_model: int = 128,
        transformer_heads: int = 4,
        transformer_layers: int = 3,
        dropout: float = 0.2,
    ):
        super().__init__()
        self.encoder = FeatureTransformerEncoder(
            num_features=num_features,
            d_model=d_model,
            nhead=transformer_heads,
            num_layers=transformer_layers,
            dropout=dropout,
        )
        self.classifier = _make_head(d_model, num_drugs, dropout)

    def forward(self, x: torch.Tensor, return_attention: bool = False):
        h, attn = self.encoder(x, return_attention=return_attention)
        logits = self.classifier(h)
        if return_attention:
            return logits, attn
        return logits


class GNNOnlyClassifier(nn.Module):
    """Standalone multi-antibiotic PyG GNN ablation model."""

    def __init__(
        self,
        num_drugs: int = 3,
        gnn_hidden: int = 128,
        gnn_layers: int = 2,
        gnn_arch: str = "GAT",
        dropout: float = 0.2,
        num_features: Optional[int] = None,
    ):
        super().__init__()
        self.encoder = GenomicGNNEncoder(
            hidden_dim=gnn_hidden,
            num_layers=gnn_layers,
            arch=gnn_arch,
            dropout=dropout,
            num_features=num_features,
        )
        self.classifier = _make_head(gnn_hidden, num_drugs, dropout)

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        h = self.encoder(x, edge_index)
        return self.classifier(h)


class HybridTransformerGNN(nn.Module):
    """Multi-antibiotic (CRO, AZM, CIP) Hybrid Transformer-Graph classifier."""

    def __init__(
        self,
        num_features: int,
        num_drugs: int = 3,
        d_model: int = 128,
        transformer_heads: int = 4,
        transformer_layers: int = 3,
        gnn_hidden: int = 128,
        gnn_layers: int = 2,
        gnn_arch: str = "GAT",
        fusion_method: str = "gated_cross_attention",
        dropout: float = 0.2,
    ):
        super().__init__()
        self.fusion_method = fusion_method
        self.transformer = FeatureTransformerEncoder(
            num_features,
            d_model=d_model,
            nhead=transformer_heads,
            num_layers=transformer_layers,
            dropout=dropout,
        )
        self.gnn = GenomicGNNEncoder(
            hidden_dim=gnn_hidden,
            num_layers=gnn_layers,
            arch=gnn_arch,
            dropout=dropout,
            num_features=num_features,
        )

        if fusion_method == "gated_cross_attention":
            self.gate = nn.Sequential(nn.Linear(d_model + gnn_hidden, d_model), nn.Sigmoid())
            self.gnn_align = nn.Linear(gnn_hidden, d_model)
            head_in = d_model
        elif fusion_method == "bilinear":
            proj_dim = min(d_model, gnn_hidden)
            self.t_proj = nn.Linear(d_model, proj_dim)
            self.g_proj = nn.Linear(gnn_hidden, proj_dim)
            self.bilinear_norm = nn.LayerNorm(proj_dim * 2)
            head_in = proj_dim * 2
        else:
            head_in = d_model + gnn_hidden

        self.classifier = _make_head(head_in, num_drugs, dropout)

    def forward(
        self,
        x: torch.Tensor,
        edge_index: torch.Tensor,
        return_attention: bool = False,
    ):
        h_t, attn = self.transformer(x, return_attention=return_attention)
        h_g = self.gnn(x, edge_index)
        if self.fusion_method == "gated_cross_attention":
            h_g_proj = self.gnn_align(h_g)
            g = self.gate(torch.cat([h_t, h_g], dim=-1))
            fused = g * h_t + (1.0 - g) * h_g_proj
        elif self.fusion_method == "bilinear":
            tp = self.t_proj(h_t)
            gp = self.g_proj(h_g)
            # Hadamard multiplicative interaction concatenated with sum
            fused = self.bilinear_norm(torch.cat([tp * gp, tp + gp], dim=-1))
        else:
            fused = torch.cat([h_t, h_g], dim=-1)

        logits = self.classifier(fused)
        if return_attention:
            return logits, attn
        return logits


class TemperatureScaler(nn.Module):
    """Post-hoc temperature scaling calibration fitted on the validation split."""

    def __init__(self, num_drugs: int = 3):
        super().__init__()
        self.temperature = nn.Parameter(torch.ones(num_drugs))

    def forward(self, logits: torch.Tensor) -> torch.Tensor:
        return logits / self.temperature.clamp(min=0.05)

    def fit(self, val_logits: torch.Tensor, val_targets: torch.Tensor, mask: torch.Tensor, max_iter: int = 50):
        # Fit safely per drug so single-class or empty validation masks never produce NaN
        fitted = []
        with torch.enable_grad():
            for d in range(val_logits.shape[1]):
                dm = mask[:, d]
                if int(dm.sum().item()) < 4 or len(torch.unique(val_targets[dm, d])) < 2:
                    fitted.append(1.0)
                    continue
                t_param = nn.Parameter(torch.ones(1, device=val_logits.device))
                opt = torch.optim.LBFGS([t_param], lr=0.05, max_iter=max_iter)

                def closure():
                    opt.zero_grad()
                    loss = F.binary_cross_entropy_with_logits(
                        val_logits[dm, d] / t_param.clamp(min=0.05),
                        val_targets[dm, d],
                    )
                    loss.backward()
                    return loss

                opt.step(closure)
                fitted.append(float(t_param.clamp(min=0.05).detach().cpu().item()))
        with torch.no_grad():
            self.temperature.copy_(torch.tensor(fitted, dtype=self.temperature.dtype, device=self.temperature.device))
        return fitted
