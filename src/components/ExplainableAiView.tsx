import { useMemo, useState } from 'react';
import { RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import { CURATED_AMR_EDGES, CURATED_AMR_NODES } from '../data/knowledgeGraph';
import type { AntibioticId, GenomeAnalysis, KnowledgeNode } from '../types/amr';
import type { BackendInferenceResult, BackendPreprocessResult } from '../utils/backendApi';
import { ModuleHeader } from './ModuleHeader';

interface ExplainableAiViewProps {
  genome: GenomeAnalysis | null;
  backendDeterminants?: BackendPreprocessResult['determinants'] | null;
  backendInference?: BackendInferenceResult | null;
}

type EdgeFilter = 'all' | 'curated' | 'cooccurrence_candidate';
type DrugFilter = 'all' | AntibioticId;

export function ExplainableAiView({
  genome,
  backendDeterminants,
  backendInference,
}: ExplainableAiViewProps) {
  const [edgeFilter, setEdgeFilter] = useState<EdgeFilter>('all');
  const [drugFilter, setDrugFilter] = useState<DrugFilter>('all');
  const [selectedNodeId, setSelectedNodeId] = useState<string>('gene_penA');
  const [zoom, setZoom] = useState(1);
  const [nodePositions, setNodePositions] = useState<Record<string, { x: number; y: number }>>(() => {
    const map: Record<string, { x: number; y: number }> = {};
    for (const n of CURATED_AMR_NODES) {
      map[n.id] = { x: n.x, y: n.y };
    }
    return map;
  });
  const [draggingId, setDraggingId] = useState<string | null>(null);

  const hasLiveDeterminants = Boolean(backendDeterminants && backendDeterminants.length > 0);
  const hasLiveAttributions = Boolean(
    backendInference && Object.keys(backendInference.geneImportance || {}).length > 0
  );

  // Set of genes flagged by AMRFinderPlus (preferred) or browser preview screening
  const matchedGeneLabels = useMemo(() => {
    if (backendDeterminants && backendDeterminants.length > 0) {
      return new Set(backendDeterminants.map((d) => d.gene.toLowerCase()));
    }
    if (!genome) return new Set<string>();
    return new Set(genome.determinants.map((d) => d.gene.toLowerCase()));
  }, [genome, backendDeterminants]);

  const isNodeMatched = (node: KnowledgeNode) => {
    if (node.category === 'antibiotic') return false;
    const base = node.label.toLowerCase().split(' ')[0];
    if (matchedGeneLabels.has(base)) return true;
    for (const label of matchedGeneLabels) {
      if (node.label.toLowerCase().includes(label) || label.includes(base)) return true;
    }
    return false;
  };

  // Aggregate live trained importance scores per curated gene node stem
  const liveScoreForNode = (node: KnowledgeNode): number | null => {
    if (!backendInference?.geneImportance) return null;
    const base = node.label.toLowerCase().split(' ')[0].replace(/[^a-z0-9]/g, '');
    let total = 0;
    let found = false;
    for (const [featKey, score] of Object.entries(backendInference.geneImportance)) {
      const stem = featKey.split(':')[0].toLowerCase().replace(/[^a-z0-9]/g, '');
      if (stem.startsWith(base) || (base.length >= 3 && stem.includes(base))) {
        total += score;
        found = true;
      }
    }
    return found ? total : null;
  };

  const visibleNodes = useMemo(() => {
    if (drugFilter === 'all') return CURATED_AMR_NODES;
    return CURATED_AMR_NODES.filter((n) => n.antibiotics.includes(drugFilter));
  }, [drugFilter]);

  const visibleNodeIds = useMemo(() => new Set(visibleNodes.map((n) => n.id)), [visibleNodes]);

  const visibleEdges = useMemo(() => {
    return CURATED_AMR_EDGES.filter((e) => {
      if (!visibleNodeIds.has(e.source) || !visibleNodeIds.has(e.target)) return false;
      if (edgeFilter !== 'all' && e.edgeType !== edgeFilter) return false;
      return true;
    });
  }, [visibleNodeIds, edgeFilter]);

  const selectedNode =
    CURATED_AMR_NODES.find((n) => n.id === selectedNodeId) || CURATED_AMR_NODES[0];

  const connectedEdges = useMemo(
    () =>
      CURATED_AMR_EDGES.filter(
        (e) => e.source === selectedNode.id || e.target === selectedNode.id
      ),
    [selectedNode.id]
  );

  const importanceRows = useMemo(() => {
    return CURATED_AMR_NODES.filter((n) => n.category !== 'antibiotic')
      .filter((n) => drugFilter === 'all' || n.antibiotics.includes(drugFilter))
      .sort((a, b) => b.literatureWeight - a.literatureWeight);
  }, [drugFilter]);

  const resetLayout = () => {
    const map: Record<string, { x: number; y: number }> = {};
    for (const n of CURATED_AMR_NODES) {
      map[n.id] = { x: n.x, y: n.y };
    }
    setNodePositions(map);
    setZoom(1);
  };

  const handleSvgPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!draggingId) return;
    const svg = e.currentTarget;
    const rect = svg.getBoundingClientRect();
    const viewW = 920 / zoom;
    const viewH = 600 / zoom;
    const x = Math.max(60, Math.min(860, ((e.clientX - rect.left) / rect.width) * viewW));
    const y = Math.max(40, Math.min(560, ((e.clientY - rect.top) / rect.height) * viewH));
    setNodePositions((prev) => ({ ...prev, [draggingId]: { x, y } }));
  };

  const nodeColor = (node: KnowledgeNode, matched: boolean, selected: boolean) => {
    if (node.category === 'antibiotic') {
      return {
        fill: selected ? '#0B5C6E' : '#0F172A',
        stroke: selected ? '#06B6D4' : '#0F172A',
        text: '#FFFFFF',
      };
    }
    if (matched) {
      return {
        fill: '#FEF3F2',
        stroke: '#B42318',
        text: '#7A271A',
      };
    }
    if (selected) {
      return {
        fill: '#E6F2F5',
        stroke: '#0B5C6E',
        text: '#084756',
      };
    }
    return {
      fill: '#FFFFFF',
      stroke: node.category === 'regulatory' ? '#B54708' : '#64748B',
      text: '#0F172A',
    };
  };

  return (
    <div className="space-y-8">
      <ModuleHeader
        title="04. Explainable AI & Gene-Mutation Evidence Graph"
        description={
          hasLiveAttributions
            ? `Showing live trained attributions (${backendInference?.geneImportanceSource.replace(/_/g, ' ')}${backendInference?.modelRunId ? ` · ${backendInference.modelRunId}` : ''}) overlaid on the curated Neisseria gonorrhoeae resistance graph.`
            : 'Interactive knowledge graph linking Neisseria gonorrhoeae resistance genes, mutations, regulatory repressors, and target antibiotics. Drag nodes, toggle curated vs candidate co-occurrence edges, and click any node to inspect literature evidence.'
        }
        capabilityTier="hybrid"
        capabilityDetail={
          hasLiveAttributions
            ? 'Live backend attributions loaded · Interactive graph active'
            : 'Interactive curated graph functional · Attention/GNNExplainer weights require trained backend'
        }
      />

      {/* Filter toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-4 bg-white border border-[#D8E0E8] rounded-lg px-4 py-3">
        <div className="flex flex-wrap items-center gap-4">
          <div className="flex flex-wrap items-center gap-1 p-1 bg-[#EEF2F6] rounded-md" role="group" aria-label="Filter graph edge type">
            {(
              [
                { id: 'all', label: 'All Edges' },
                { id: 'curated', label: 'Curated Knowledge' },
                { id: 'cooccurrence_candidate', label: 'Co-occurrence Candidates' },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setEdgeFilter(opt.id)}
                className={`px-3 py-1.5 text-[12px] font-medium rounded whitespace-nowrap transition-colors ${
                  edgeFilter === opt.id
                    ? 'bg-white text-[#0F172A] shadow-sm'
                    : 'text-[#526071] hover:text-[#0F172A]'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1 p-1 bg-[#EEF2F6] rounded-md" role="group" aria-label="Filter by antibiotic">
            {(
              [
                { id: 'all', label: 'All Drugs' },
                { id: 'ceftriaxone', label: 'CRO' },
                { id: 'azithromycin', label: 'AZM' },
                { id: 'ciprofloxacin', label: 'CIP' },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setDrugFilter(opt.id)}
                className={`px-2.5 py-1.5 text-[12px] font-medium rounded whitespace-nowrap transition-colors ${
                  drugFilter === opt.id
                    ? 'bg-white text-[#0F172A] shadow-sm'
                    : 'text-[#526071] hover:text-[#0F172A]'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.75, Number((z - 0.1).toFixed(2))))}
            aria-label="Zoom out graph"
            className="p-2 rounded border border-[#D8E0E8] hover:bg-[#F8FAFC] text-[#334155]"
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </button>
          <span className="font-mono text-[12px] text-[#526071] w-12 text-center tabular-nums">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(1.3, Number((z + 0.1).toFixed(2))))}
            aria-label="Zoom in graph"
            className="p-2 rounded border border-[#D8E0E8] hover:bg-[#F8FAFC] text-[#334155]"
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={resetLayout}
            aria-label="Reset graph layout"
            className="p-2 rounded border border-[#D8E0E8] hover:bg-[#F8FAFC] text-[#334155] ml-1"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Main Graph + Inspector split */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-stretch">
        <div className="xl:col-span-8 bg-white border border-[#D8E0E8] rounded-lg overflow-hidden flex flex-col">
          <div className="px-4 py-2.5 border-b border-[#E2E8F0] flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-[#526071]">
            <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1">
              <span>— Curated mechanism</span>
              <span>- - Co-occurrence candidate</span>
              <span className="text-[#B42318] font-medium">Red: Matched in genome</span>
            </div>
            <span className="font-mono tabular-nums whitespace-nowrap">
              {visibleNodes.length} nodes · {visibleEdges.length} edges
            </span>
          </div>
          <div className="flex-1 bg-[#F8FAFC] min-h-[440px] relative overflow-hidden">
            <svg
              viewBox={`0 0 ${920 / zoom} ${600 / zoom}`}
              className="w-full h-full min-h-[440px] select-none touch-none"
              role="img"
              aria-label="Interactive Neisseria gonorrhoeae gene-mutation-antibiotic evidence graph"
              onPointerMove={handleSvgPointerMove}
              onPointerUp={() => setDraggingId(null)}
              onPointerLeave={() => setDraggingId(null)}
            >
              {/* Edges */}
              {visibleEdges.map((edge) => {
                const sPos = nodePositions[edge.source];
                const tPos = nodePositions[edge.target];
                if (!sPos || !tPos) return null;
                const isHighlighted =
                  edge.source === selectedNode.id || edge.target === selectedNode.id;
                return (
                  <line
                    key={edge.id}
                    x1={sPos.x}
                    y1={sPos.y}
                    x2={tPos.x}
                    y2={tPos.y}
                    stroke={
                      isHighlighted
                        ? '#0B5C6E'
                        : edge.edgeType === 'curated'
                          ? '#64748B'
                          : '#94A3B8'
                    }
                    strokeWidth={isHighlighted ? 2.4 : 1.3}
                    strokeDasharray={edge.edgeType === 'cooccurrence_candidate' ? '6 4' : undefined}
                    opacity={isHighlighted ? 0.95 : 0.6}
                  />
                );
              })}

              {/* Nodes */}
              {visibleNodes.map((node) => {
                const pos = nodePositions[node.id] || { x: node.x, y: node.y };
                const matched = isNodeMatched(node);
                const selected = node.id === selectedNode.id;
                const palette = nodeColor(node, matched, selected);
                const boxW = node.category === 'antibiotic' ? 128 : Math.max(96, node.label.length * 8 + 26);
                const boxH = node.category === 'antibiotic' ? 40 : 34;

                return (
                  <g
                    key={node.id}
                    transform={`translate(${pos.x}, ${pos.y})`}
                    onClick={() => setSelectedNodeId(node.id)}
                    onPointerDown={(e) => {
                      e.stopPropagation();
                      setDraggingId(node.id);
                      setSelectedNodeId(node.id);
                    }}
                    className="cursor-pointer"
                    role="button"
                    tabIndex={0}
                    aria-label={`${node.label} (${node.category})${matched ? ', matched in uploaded genome' : ''}`}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        setSelectedNodeId(node.id);
                      }
                    }}
                  >
                    <rect
                      x={-boxW / 2}
                      y={-boxH / 2}
                      width={boxW}
                      height={boxH}
                      rx={node.category === 'antibiotic' ? 6 : 17}
                      fill={palette.fill}
                      stroke={palette.stroke}
                      strokeWidth={selected || matched ? 2.4 : 1.2}
                    />
                    <text
                      textAnchor="middle"
                      dominantBaseline="central"
                      fill={palette.text}
                      fontSize={node.category === 'antibiotic' ? 13 : 12}
                      fontWeight={node.category === 'antibiotic' || matched ? 600 : 500}
                      fontFamily={
                        node.category === 'antibiotic'
                          ? 'Plus Jakarta Sans, sans-serif'
                          : 'JetBrains Mono, monospace'
                      }
                    >
                      {node.label}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>
        </div>

        {/* Node Inspector Panel */}
        <aside className="xl:col-span-4 bg-white border border-[#D8E0E8] rounded-lg p-5 flex flex-col gap-4">
          <div className="pb-3 border-b border-[#E2E8F0]">
            <div className="text-[11.5px] font-mono text-[#526071] capitalize">
              {selectedNode.category}
              {isNodeMatched(selectedNode) && (
                <span className="text-[#B42318] font-semibold">
                  {hasLiveDeterminants ? ' · Matched (AMRFinderPlus)' : ' · Matched in preview'}
                </span>
              )}
            </div>
            <h2 className="text-[20px] font-semibold text-[#0F172A] mt-0.5">{selectedNode.label}</h2>
          </div>

          <p className="text-[13.5px] text-[#334155] leading-relaxed">{selectedNode.description}</p>

          <div>
            <h3 className="text-[12px] font-semibold text-[#0F172A] mb-1">Resistance Mechanism</h3>
            <p className="text-[13px] text-[#526071] leading-snug">{selectedNode.mechanism}</p>
          </div>

          {selectedNode.knownMutations.length > 0 && (
            <div>
              <h3 className="text-[12px] font-semibold text-[#0F172A] mb-1.5">
                Known Reference Mutations / Alleles
              </h3>
              <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 font-mono text-[12px] text-[#0B5C6E]">
                {selectedNode.knownMutations.map((m, idx) => (
                  <span key={m} className="whitespace-nowrap">
                    {m}
                    {idx < selectedNode.knownMutations.length - 1 && (
                      <span className="text-[#94A3B8] ml-1.5" aria-hidden="true">·</span>
                    )}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div>
            <h3 className="text-[12px] font-semibold text-[#0F172A] mb-1.5">
              Connected Edges ({connectedEdges.length})
            </h3>
            <ul className="space-y-2 text-[12.5px]">
              {connectedEdges.map((edge) => {
                const otherId = edge.source === selectedNode.id ? edge.target : edge.source;
                const other = CURATED_AMR_NODES.find((n) => n.id === otherId);
                return (
                  <li
                    key={edge.id}
                    className="pb-2 border-b border-[#E2E8F0] last:border-b-0 flex flex-col gap-0.5"
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedNodeId(otherId)}
                      className="text-left font-medium text-[#0B5C6E] hover:underline w-fit"
                    >
                      {other?.label || otherId}
                    </button>
                    <span className="text-[#526071]">
                      {edge.relationship} ·{' '}
                      <span className="font-mono text-[11px]">
                        {edge.edgeType === 'curated' ? 'curated' : edge.evidenceLevel}
                      </span>
                    </span>
                  </li>
                );
              })}
            </ul>
          </div>

          <div className="mt-auto pt-3 border-t border-[#E2E8F0] text-[12px] text-[#526071]">
            <span className="font-medium text-[#0F172A]">Source:</span> {selectedNode.citation}
            {hasLiveAttributions ? (
              <p className="mt-1 text-[#065F46]">
                Live attribution score ({backendInference?.geneImportanceSource.replace(/_/g, ' ')}):{' '}
                <strong className="font-mono">
                  {liveScoreForNode(selectedNode)?.toFixed(4) ?? '0.0000'}
                </strong>
                {backendInference && backendInference.edgeAttributions.length > 0 && (
                  <span> · {backendInference.edgeAttributions.length} edge weights loaded</span>
                )}
              </p>
            ) : (
              <p className="mt-1">
                Trained Transformer attention rollout and GNNExplainer edge masks will populate this panel once checkpoints are connected via FastAPI.
              </p>
            )}
          </div>
        </aside>
      </div>

      {/* Gene-level literature importance table */}
      <section className="bg-white border border-[#D8E0E8] rounded-lg overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[#D8E0E8] flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">
            {hasLiveAttributions
              ? 'Gene-Level Importance (Live Backend Attributions + Literature)'
              : 'Gene-Level Importance Reference (Literature Priority)'}
          </h2>
          <span
            className={`text-[12px] font-medium ${
              hasLiveAttributions ? 'text-[#065F46]' : 'text-[#B54708]'
            }`}
          >
            {hasLiveAttributions
              ? `Source: ${backendInference?.geneImportanceSource.replace(/_/g, ' ')}`
              : 'Curated literature relevance — NOT trained SHAP / attention scores'}
          </span>
        </div>
        <div className="overflow-x-auto scientific-scroll">
          <table className="w-full text-left border-collapse text-[13px]">
            <thead>
              <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                <th className="py-2.5 px-4 font-medium">Gene / Locus</th>
                <th className="py-2.5 px-4 font-medium">Antibiotics</th>
                <th className="py-2.5 px-4 font-medium w-[220px]">Curated Priority</th>
                <th className="py-2.5 px-4 font-medium">Genome Status</th>
                <th className="py-2.5 px-4 font-medium">Trained Attribution</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {importanceRows.map((node) => {
                const matched = isNodeMatched(node);
                const liveScore = liveScoreForNode(node);
                return (
                  <tr
                    key={node.id}
                    className={`hover:bg-[#F8FAFC] ${selectedNodeId === node.id ? 'bg-[#E6F2F5]/50' : ''}`}
                  >
                    <td className="py-2 px-4 whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => setSelectedNodeId(node.id)}
                        className="font-mono font-semibold text-[#0B5C6E] hover:underline"
                      >
                        {node.label}
                      </button>
                    </td>
                    <td className="py-2 px-4 capitalize text-[#334155] whitespace-nowrap">
                      {node.antibiotics.join(', ')}
                    </td>
                    <td className="py-2 px-4">
                      <div className="flex items-center gap-2.5">
                        <div className="flex-1 h-2 bg-[#EEF2F6] rounded-full overflow-hidden">
                          <div
                            className="h-full bg-[#0B5C6E]"
                            style={{ width: `${Math.round(node.literatureWeight * 100)}%` }}
                          />
                        </div>
                        <span className="font-mono text-[11.5px] text-[#526071] w-9 text-right tabular-nums">
                          {node.literatureWeight.toFixed(2)}
                        </span>
                      </div>
                    </td>
                    <td className="py-2 px-4 text-[12px] whitespace-nowrap">
                      {!genome && !hasLiveDeterminants ? (
                        <span className="text-[#526071]">No FASTA</span>
                      ) : matched ? (
                        <span className="font-semibold text-[#B42318]">
                          {hasLiveDeterminants ? 'Matched (AMRFinderPlus)' : 'Matched (preview)'}
                        </span>
                      ) : (
                        <span className="text-[#526071]">Not matched</span>
                      )}
                    </td>
                    <td className="py-2 px-4 font-mono text-[12px] whitespace-nowrap tabular-nums">
                      {liveScore !== null ? (
                        <span className="text-[#065F46] font-semibold">{liveScore.toFixed(4)}</span>
                      ) : hasLiveAttributions ? (
                        <span className="text-[#526071]">0.0000</span>
                      ) : (
                        <span className="text-[#526071]">Pending backend</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
