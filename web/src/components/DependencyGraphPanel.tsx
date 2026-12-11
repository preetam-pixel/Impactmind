import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type WheelEvent as ReactWheelEvent,
} from 'react';
import type { AnalysisResult, GraphEdge, GraphNode } from '../types/api';
import { Badge, Button, fieldClass, Panel, SlidingTabs } from './ui';

type NodeRole = 'changed' | 'impacted' | 'context';
type ScopeMode = 'impact' | 'all';
type LayoutMode = 'physics' | 'layered';

interface PositionedNode {
  node: GraphNode;
  role: NodeRole;
  depth: number | null;
  x: number;
  y: number;
}

interface SimBody {
  id: string;
  role: NodeRole;
  x: number;
  y: number;
  vx: number;
  vy: number;
  anchorX: number;
  anchorY: number;
}

const NODE_W = 196;
const NODE_H = 54;
const COL_GAP = 104;
const ROW_GAP = 22;
const PAD_X = 32;
const PAD_Y = 44;
const MAX_RENDERED_NODES = 48;

const rolePalette: Record<
  NodeRole,
  { fill: string; stroke: string; text: string; badge: 'peach' | 'accent' | 'mint'; label: string }
> = {
  changed: {
    fill: '#FFF7ED',
    stroke: '#F5B99D',
    text: '#9A3412',
    badge: 'peach',
    label: 'Changed',
  },
  impacted: {
    fill: '#EEF3FE',
    stroke: '#8EB8F5',
    text: '#1E40AF',
    badge: 'accent',
    label: 'Impacted',
  },
  context: {
    fill: '#FFFFFF',
    stroke: '#D5D8E4',
    text: '#273149',
    badge: 'mint',
    label: 'Context',
  },
};

function shortLabel(text: string, limit = 24): string {
  if (text.length <= limit) return text;
  return `${text.slice(0, limit - 1)}…`;
}

function isReducedMotion(): boolean {
  if (typeof window === 'undefined') return true;
  if (typeof navigator !== 'undefined' && /jsdom/i.test(navigator.userAgent)) return true;
  return Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
}

export function DependencyGraphPanel({ result }: { result: AnalysisResult }) {
  const snapshot = result.graph_snapshot;
  const [scope, setScope] = useState<ScopeMode>('impact');
  const [layoutMode, setLayoutMode] = useState<LayoutMode>('physics');
  const [relationFilter, setRelationFilter] = useState<string>('all');
  const [query, setQuery] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [simPositions, setSimPositions] = useState<Record<string, { x: number; y: number }>>({});

  const simRef = useRef<Map<string, SimBody>>(new Map());
  const wakeSimRef = useRef<(() => void) | null>(null);
  const dragRef = useRef<{
    kind: 'node' | 'pan';
    nodeId?: string;
    startClientX: number;
    startClientY: number;
    origX: number;
    origY: number;
    moved: boolean;
  } | null>(null);

  const changedPaths = useMemo(
    () => new Set((result.changed_files ?? []).map((file) => file.path)),
    [result.changed_files],
  );

  const changedSymbolIds = useMemo(() => {
    const ids = new Set<string>();
    for (const item of result.changed_symbols ?? []) {
      if (item && typeof item === 'object' && 'symbol_id' in item) {
        const sid = (item as { symbol_id?: unknown }).symbol_id;
        if (typeof sid === 'string' && sid) ids.add(sid);
      }
    }
    return ids;
  }, [result.changed_symbols]);

  const impactById = useMemo(() => {
    const map = new Map<string, number>();
    for (const item of result.impacted_components ?? []) {
      map.set(item.component_id, item.depth);
    }
    return map;
  }, [result.impacted_components]);

  const relations = useMemo(() => {
    const set = new Set<string>();
    for (const edge of snapshot?.edges ?? []) {
      set.add(edge.relation);
    }
    return ['all', ...Array.from(set).sort()];
  }, [snapshot]);

  const { positioned, visibleEdges, width, height, totalMatched, truncated } = useMemo(() => {
    const allNodes = snapshot?.nodes ?? [];
    const allEdges = snapshot?.edges ?? [];
    if (allNodes.length === 0) {
      return {
        positioned: [] as PositionedNode[],
        visibleEdges: [] as GraphEdge[],
        width: 680,
        height: 220,
        totalMatched: 0,
        truncated: false,
      };
    }

    const roleOf = (node: GraphNode): NodeRole => {
      if (changedSymbolIds.size > 0) {
        if (changedSymbolIds.has(node.node_id)) return 'changed';
        if (impactById.has(node.node_id)) return 'impacted';
        return 'context';
      }
      if (changedPaths.has(node.file_path)) return 'changed';
      if (impactById.has(node.node_id)) return 'impacted';
      return 'context';
    };

    const activeEdges =
      relationFilter === 'all'
        ? allEdges
        : allEdges.filter((edge) => edge.relation === relationFilter);

    const focalIds = new Set<string>();
    for (const node of allNodes) {
      if (roleOf(node) !== 'context') focalIds.add(node.node_id);
    }

    const scopeIds = new Set<string>();
    if (scope === 'impact' && focalIds.size > 0) {
      for (const id of focalIds) scopeIds.add(id);
      for (const edge of activeEdges) {
        if (focalIds.has(edge.source) || focalIds.has(edge.target)) {
          scopeIds.add(edge.source);
          scopeIds.add(edge.target);
        }
      }
    } else {
      for (const node of allNodes) scopeIds.add(node.node_id);
    }

    const term = query.trim().toLowerCase();
    let filtered = allNodes.filter((node) => {
      if (!scopeIds.has(node.node_id)) return false;
      if (!term) return true;
      return (
        node.label.toLowerCase().includes(term) ||
        node.file_path.toLowerCase().includes(term) ||
        node.node_id.toLowerCase().includes(term)
      );
    });

    if (filtered.length === 0 && scope === 'impact' && !term) {
      filtered = [...allNodes];
    }

    const roleWeight: Record<NodeRole, number> = { changed: 0, impacted: 1, context: 2 };
    filtered.sort((a, b) => {
      const rw = roleWeight[roleOf(a)] - roleWeight[roleOf(b)];
      if (rw !== 0) return rw;
      const da = impactById.get(a.node_id) ?? 99;
      const db = impactById.get(b.node_id) ?? 99;
      if (da !== db) return da - db;
      return a.label.localeCompare(b.label);
    });

    const isTruncated = filtered.length > MAX_RENDERED_NODES;
    const totalMatchedCount = filtered.length;
    const capped = filtered.slice(0, MAX_RENDERED_NODES);

    const columns: Record<NodeRole, GraphNode[]> = { changed: [], impacted: [], context: [] };
    for (const node of capped) {
      columns[roleOf(node)].push(node);
    }

    const activeColumns = (['changed', 'impacted', 'context'] as const).filter(
      (key) => columns[key].length > 0,
    );

    let maxRows = 1;
    const nodesOut: PositionedNode[] = [];
    activeColumns.forEach((col, colIndex) => {
      const list = columns[col];
      maxRows = Math.max(maxRows, list.length);
      list.forEach((node, rowIndex) => {
        const x = PAD_X + colIndex * (NODE_W + COL_GAP);
        const y = PAD_Y + rowIndex * (NODE_H + ROW_GAP);
        nodesOut.push({
          node,
          role: col,
          depth: impactById.get(node.node_id) ?? null,
          x,
          y,
        });
      });
    });

    const keptIds = new Set(nodesOut.map((item) => item.node.node_id));
    const edgesOut = activeEdges.filter(
      (edge) => keptIds.has(edge.source) && keptIds.has(edge.target),
    );

    const svgWidth = Math.max(
      700,
      PAD_X * 2 + activeColumns.length * NODE_W + Math.max(0, activeColumns.length - 1) * COL_GAP,
    );
    const svgHeight = Math.max(
      260,
      PAD_Y + maxRows * NODE_H + Math.max(0, maxRows - 1) * ROW_GAP + 40,
    );

    return {
      positioned: nodesOut,
      visibleEdges: edgesOut,
      width: svgWidth,
      height: svgHeight,
      totalMatched: totalMatchedCount,
      truncated: isTruncated,
    };
  }, [snapshot, changedPaths, changedSymbolIds, impactById, scope, relationFilter, query]);

  // Physics force simulation loop for 'physics' mode
  useEffect(() => {
    if (positioned.length === 0) {
      simRef.current.clear();
      setSimPositions({});
      return;
    }

    const nextBodies = new Map<string, SimBody>();
    const reduce = isReducedMotion();

    positioned.forEach((item, idx) => {
      const prev = simRef.current.get(item.node.node_id);
      const jitterY = layoutMode === 'physics' && !reduce ? ((idx % 3) - 1) * 14 : 0;
      nextBodies.set(item.node.node_id, {
        id: item.node.node_id,
        role: item.role,
        x: prev ? prev.x : item.x,
        y: prev ? prev.y : item.y + jitterY,
        vx: prev ? prev.vx * 0.4 : 0,
        vy: prev ? prev.vy * 0.4 : 0,
        anchorX: item.x,
        anchorY: item.y,
      });
    });
    simRef.current = nextBodies;

    if (layoutMode !== 'physics' || reduce) {
      const snapped: Record<string, { x: number; y: number }> = {};
      for (const item of positioned) {
        snapped[item.node.node_id] = { x: item.x, y: item.y };
      }
      setSimPositions(snapped);
      return;
    }

    let rafId = 0;
    let running = true;

    const stepSimulation = () => {
      if (!running) return;
      const bodies = Array.from(simRef.current.values());
      const byId = simRef.current;

      // Bounding-box soft repulsion + spring attraction along directed edges + anchor pull
      for (let i = 0; i < bodies.length; i++) {
        const a = bodies[i];
        const isDragged = dragRef.current?.kind === 'node' && dragRef.current.nodeId === a.id;
        if (isDragged) continue;

        // Gentle spring toward semantic column anchor so Changed stays left and Impacted stays middle/right
        a.vx += (a.anchorX - a.x) * 0.045;
        a.vy += (a.anchorY - a.y) * 0.045;

        for (let j = i + 1; j < bodies.length; j++) {
          const b = bodies[j];
          const dx = a.x - b.x;
          const dy = a.y - b.y;
          const minDx = NODE_W + 26;
          const minDy = NODE_H + 16;
          const absX = Math.abs(dx);
          const absY = Math.abs(dy);

          if (absX < minDx && absY < minDy) {
            const overlapX = minDx - absX;
            const overlapY = minDy - absY;
            const push = 0.085;
            if (overlapY < overlapX) {
              const dirY = dy >= 0 ? 1 : -1;
              a.vy += dirY * overlapY * push;
              b.vy -= dirY * overlapY * push;
            } else {
              const dirX = dx >= 0 ? 1 : -1;
              a.vx += dirX * overlapX * push;
              b.vx -= dirX * overlapX * push;
            }
          }
        }
      }

      // Edge spring pulls connected modules slightly closer vertically while keeping readable horizontal flow
      for (const edge of visibleEdges) {
        const src = byId.get(edge.source);
        const dst = byId.get(edge.target);
        if (!src || !dst) continue;
        const dy = dst.y - src.y;
        const pull = dy * 0.025;
        if (!(dragRef.current?.kind === 'node' && dragRef.current.nodeId === src.id)) {
          src.vy += pull;
        }
        if (!(dragRef.current?.kind === 'node' && dragRef.current.nodeId === dst.id)) {
          dst.vy -= pull;
        }
      }

      let totalEnergy = 0;
      const snapshotPos: Record<string, { x: number; y: number }> = {};

      for (const body of bodies) {
        const isDragged = dragRef.current?.kind === 'node' && dragRef.current.nodeId === body.id;
        if (!isDragged) {
          body.vx *= 0.82;
          body.vy *= 0.82;
          body.x = Math.max(12, Math.min(width - NODE_W - 12, body.x + body.vx));
          body.y = Math.max(28, Math.min(height - NODE_H - 12, body.y + body.vy));
        }
        totalEnergy += Math.abs(body.vx) + Math.abs(body.vy);
        snapshotPos[body.id] = { x: body.x, y: body.y };
      }

      setSimPositions(snapshotPos);

      if (totalEnergy > 0.25 || dragRef.current?.kind === 'node') {
        rafId = requestAnimationFrame(stepSimulation);
      } else {
        rafId = 0;
      }
    };

    const wake = () => {
      if (!running) return;
      if (!rafId) rafId = requestAnimationFrame(stepSimulation);
    };
    wakeSimRef.current = wake;
    rafId = requestAnimationFrame(stepSimulation);

    return () => {
      running = false;
      wakeSimRef.current = null;
      if (rafId) cancelAnimationFrame(rafId);
    };
  }, [positioned, visibleEdges, layoutMode, width, height]);

  const liveNodes = useMemo<PositionedNode[]>(() => {
    if (layoutMode !== 'physics') return positioned;
    return positioned.map((item) => {
      const live = simPositions[item.node.node_id];
      return live ? { ...item, x: live.x, y: live.y } : item;
    });
  }, [positioned, simPositions, layoutMode]);

  const posById = useMemo(
    () => new Map(liveNodes.map((item) => [item.node.node_id, item])),
    [liveNodes],
  );

  const selected = useMemo(
    () => (selectedId ? posById.get(selectedId) ?? null : null),
    [selectedId, posById],
  );

  const selectedIncoming = useMemo(
    () =>
      selected
        ? (snapshot?.edges ?? []).filter((edge) => edge.target === selected.node.node_id)
        : [],
    [selected, snapshot],
  );

  const selectedOutgoing = useMemo(
    () =>
      selected
        ? (snapshot?.edges ?? []).filter((edge) => edge.source === selected.node.node_id)
        : [],
    [selected, snapshot],
  );

  function resetSimulationAndView() {
    setZoom(1);
    setPan({ x: 0, y: 0 });
    for (const item of positioned) {
      const body = simRef.current.get(item.node.node_id);
      if (body) {
        body.x = item.x;
        body.y = item.y;
        body.vx = 0;
        body.vy = (Math.random() - 0.5) * 4;
      }
    }
    wakeSimRef.current?.();
  }

  function handleCanvasWheel(event: ReactWheelEvent<HTMLDivElement>) {
    if (!event.ctrlKey && !event.metaKey) return;
    if (Math.abs(event.deltaY) < 1) return;
    event.preventDefault();
    const factor = event.deltaY < 0 ? 1.08 : 0.92;
    setZoom((prev) => Math.max(0.55, Math.min(1.75, Number((prev * factor).toFixed(2)))));
  }

  function handleNodePointerDown(event: ReactPointerEvent<SVGGElement>, item: PositionedNode) {
    event.stopPropagation();
    const target = event.currentTarget;
    target.setPointerCapture?.(event.pointerId);
    dragRef.current = {
      kind: 'node',
      nodeId: item.node.node_id,
      startClientX: event.clientX,
      startClientY: event.clientY,
      origX: item.x,
      origY: item.y,
      moved: false,
    };
    wakeSimRef.current?.();
  }

  function handleBgPointerDown(event: ReactPointerEvent<SVGSVGElement>) {
    dragRef.current = {
      kind: 'pan',
      startClientX: event.clientX,
      startClientY: event.clientY,
      origX: pan.x,
      origY: pan.y,
      moved: false,
    };
  }

  function handleSvgPointerMove(event: ReactPointerEvent<SVGSVGElement>) {
    const drag = dragRef.current;
    if (!drag) return;
    const dx = event.clientX - drag.startClientX;
    const dy = event.clientY - drag.startClientY;
    if (Math.hypot(dx, dy) > 4) {
      drag.moved = true;
    }

    if (drag.kind === 'pan') {
      setPan({ x: drag.origX + dx, y: drag.origY + dy });
      return;
    }

    if (drag.kind === 'node' && drag.nodeId) {
      const body = simRef.current.get(drag.nodeId);
      const nextX = Math.max(12, Math.min(width - NODE_W - 12, drag.origX + dx / zoom));
      const nextY = Math.max(28, Math.min(height - NODE_H - 12, drag.origY + dy / zoom));
      if (body) {
        body.x = nextX;
        body.y = nextY;
        body.vx = 0;
        body.vy = 0;
      }
      setSimPositions((prev) => ({
        ...prev,
        [drag.nodeId as string]: { x: nextX, y: nextY },
      }));
      wakeSimRef.current?.();
    }
  }

  function handleSvgPointerUp() {
    const drag = dragRef.current;
    dragRef.current = null;
    if (!drag) return;
    if (drag.kind === 'node' && drag.nodeId && !drag.moved) {
      setSelectedId((prev) => (prev === drag.nodeId ? null : (drag.nodeId ?? null)));
    }
    wakeSimRef.current?.();
  }

  const totalNodes = snapshot?.nodes.length ?? 0;
  const totalEdges = snapshot?.edges.length ?? 0;
  const cycles = snapshot?.cycles ?? [];
  const reduced = isReducedMotion();

  return (
    <Panel
      title={`Dependency graph (${totalNodes} nodes · ${totalEdges} edges)`}
      subtitle="Interactive physics graph: drag nodes to explore coupling, use Ctrl+scroll or +/− to zoom, and click a node to inspect blast radius."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="peach">Changed</Badge>
          <Badge tone="accent">Impacted</Badge>
          <Badge tone="mint">Context</Badge>
          {cycles.length > 0 ? <Badge tone="danger">{cycles.length} cycle(s)</Badge> : null}
        </div>
      }
    >
      {!snapshot || totalNodes === 0 ? (
        <p className="rounded-[12px] border border-dashed border-line-strong bg-raised px-3 py-6 text-center text-xs text-muted">
          No dependency graph snapshot was recorded for this analysis.
        </p>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <SlidingTabs
              ariaLabel="Graph scope"
              compact
              value={scope}
              onChange={setScope}
              options={[
                { value: 'impact', label: 'Impact subgraph' },
                { value: 'all', label: `All nodes (${totalNodes})` },
              ]}
            />

            <SlidingTabs
              ariaLabel="Graph layout"
              compact
              value={layoutMode}
              onChange={setLayoutMode}
              options={[
                { value: 'physics', label: 'Physics force' },
                { value: 'layered', label: 'Layered columns' },
              ]}
            />

            <select
              aria-label="Filter graph relations"
              value={relationFilter}
              onChange={(event) => setRelationFilter(event.target.value)}
              className="rounded-[10px] border border-line bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus-visible:ring-2 focus-visible:ring-accent/40"
            >
              {relations.map((rel) => (
                <option key={rel} value={rel}>
                  {rel === 'all' ? 'All relations' : rel}
                </option>
              ))}
            </select>

            <div className="min-w-[180px] flex-1">
              <input
                aria-label="Filter graph nodes"
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Filter nodes by file or symbol…"
                className={`${fieldClass} !py-1.5 !text-xs`}
              />
            </div>

            <div className="flex items-center gap-1 rounded-[10px] border border-line bg-raised p-1">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setZoom((z) => Math.max(0.55, Number((z - 0.15).toFixed(2))))}
                aria-label="Zoom out graph"
                className="!h-6 !px-2"
              >
                −
              </Button>
              <span className="min-w-[40px] text-center font-mono text-[11px] text-muted tabular-nums">
                {Math.round(zoom * 100)}%
              </span>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setZoom((z) => Math.min(1.75, Number((z + 0.15).toFixed(2))))}
                aria-label="Zoom in graph"
                className="!h-6 !px-2"
              >
                +
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={resetSimulationAndView}
                aria-label="Reset graph view"
                className="!h-6 !px-2"
              >
                Reset
              </Button>
            </div>
          </div>

          {truncated ? (
            <p className="text-xs text-risk-medium">
              Showing {MAX_RENDERED_NODES} of {totalMatched} matching nodes for readability. Narrow
              the filter to focus on a module.
            </p>
          ) : null}

          <div className="grid gap-4 lg:grid-cols-[1fr_280px]">
            <div
              onWheel={handleCanvasWheel}
              className="relative overflow-auto rounded-[12px] border border-line bg-canvas"
              style={{
                backgroundImage: 'radial-gradient(rgba(129, 134, 154, 0.16) 1px, transparent 1px)',
                backgroundSize: '20px 20px',
              }}
            >
              {liveNodes.length === 0 ? (
                <p className="p-8 text-center text-xs text-muted">
                  No nodes match the current filter.
                </p>
              ) : (
                <svg
                  role="img"
                  aria-label="Dependency graph visualization"
                  width={width}
                  height={height}
                  onPointerDown={handleBgPointerDown}
                  onPointerMove={handleSvgPointerMove}
                  onPointerUp={handleSvgPointerUp}
                  onPointerLeave={handleSvgPointerUp}
                  className="block cursor-grab touch-none select-none active:cursor-grabbing"
                >
                  <defs>
                    <marker
                      id="graph-arrow"
                      viewBox="0 0 10 10"
                      refX="9"
                      refY="5"
                      markerWidth="6"
                      markerHeight="6"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 1 L 10 5 L 0 9 z" fill="#81869A" />
                    </marker>
                    <marker
                      id="graph-arrow-active"
                      viewBox="0 0 10 10"
                      refX="9"
                      refY="5"
                      markerWidth="6"
                      markerHeight="6"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 1 L 10 5 L 0 9 z" fill="#557DEB" />
                    </marker>
                    <marker
                      id="graph-arrow-impact"
                      viewBox="0 0 10 10"
                      refX="9"
                      refY="5"
                      markerWidth="6"
                      markerHeight="6"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 1 L 10 5 L 0 9 z" fill="#D97706" />
                    </marker>
                  </defs>

                  <g
                    transform={`translate(${pan.x}, ${pan.y}) scale(${zoom})`}
                    style={{ transformOrigin: 'center center' }}
                  >
                    {layoutMode === 'layered'
                      ? (['changed', 'impacted', 'context'] as const).map((colRole) => {
                          const colNode = positioned.find((item) => item.role === colRole);
                          if (!colNode) return null;
                          return (
                            <text
                              key={colRole}
                              x={colNode.x}
                              y={24}
                              fill="#81869A"
                              fontSize="11"
                              fontWeight="600"
                            >
                              {rolePalette[colRole].label}
                            </text>
                          );
                        })
                      : null}

                    {visibleEdges.map((edge, idx) => {
                      const from = posById.get(edge.source);
                      const to = posById.get(edge.target);
                      if (!from || !to) return null;

                      const isSelectedEdge =
                        selectedId !== null &&
                        (edge.source === selectedId || edge.target === selectedId);
                      const touchesChanged = from.role === 'changed' || to.role === 'changed';
                      const dimmed = selectedId !== null && !isSelectedEdge;

                      const forward = to.x >= from.x;
                      const x1 = forward ? from.x + NODE_W : from.x;
                      const y1 = from.y + NODE_H / 2;
                      const x2 = forward ? to.x : to.x + NODE_W;
                      const y2 = to.y + NODE_H / 2;
                      const span = Math.max(40, Math.abs(x2 - x1) * 0.5);
                      const curve =
                        Math.abs(from.x - to.x) < 20
                          ? `M ${from.x + NODE_W} ${y1} C ${from.x + NODE_W + 48} ${y1}, ${to.x + NODE_W + 48} ${y2}, ${to.x + NODE_W} ${y2}`
                          : `M ${x1} ${y1} C ${forward ? x1 + span : x1 - span} ${y1}, ${forward ? x2 - span : x2 + span} ${y2}, ${x2} ${y2}`;

                      const edgeColor = isSelectedEdge
                        ? '#557DEB'
                        : touchesChanged && !dimmed
                          ? '#E09153'
                          : dimmed
                            ? 'rgba(129, 134, 154, 0.14)'
                            : 'rgba(129, 134, 154, 0.44)';

                      const animatePulse = !reduced && (isSelectedEdge || (touchesChanged && !dimmed));

                      return (
                        <g key={`${edge.source}-${edge.target}-${edge.relation}-${idx}`}>
                          <path
                            d={curve}
                            fill="none"
                            stroke={edgeColor}
                            strokeWidth={isSelectedEdge ? 2.2 : touchesChanged ? 1.6 : 1.25}
                            strokeDasharray={isSelectedEdge ? '6 4' : undefined}
                            className={
                              isSelectedEdge ? 'animate-flow-dash' : 'transition-opacity duration-200'
                            }
                            markerEnd={
                              isSelectedEdge
                                ? 'url(#graph-arrow-active)'
                                : touchesChanged
                                  ? 'url(#graph-arrow-impact)'
                                  : 'url(#graph-arrow)'
                            }
                          >
                            <title>{`${edge.source} —${edge.relation}→ ${edge.target} (${edge.confidence})`}</title>
                          </path>
                          {animatePulse ? (
                            <circle
                              r={isSelectedEdge ? 3.5 : 2.6}
                              fill={isSelectedEdge ? '#557DEB' : '#F59E0B'}
                              opacity={0.9}
                            >
                              <animateMotion
                                dur={`${1.6 + (idx % 4) * 0.25}s`}
                                repeatCount="indefinite"
                                path={curve}
                              />
                            </circle>
                          ) : null}
                        </g>
                      );
                    })}

                    {liveNodes.map((item) => {
                      const palette = rolePalette[item.role];
                      const isSelected = selectedId === item.node.node_id;
                      return (
                        <g
                          key={item.node.node_id}
                          transform={`translate(${item.x}, ${item.y})`}
                          onPointerDown={(event) => handleNodePointerDown(event, item)}
                          onClick={(event) => event.stopPropagation()}
                          className="cursor-grab active:cursor-grabbing"
                        >
                          {isSelected ? (
                            <rect
                              x={-4}
                              y={-4}
                              width={NODE_W + 8}
                              height={NODE_H + 8}
                              rx={13}
                              fill="none"
                              stroke="#557DEB"
                              strokeWidth={2}
                              className="animate-halo-pulse origin-center"
                            />
                          ) : null}
                          <rect
                            width={NODE_W}
                            height={NODE_H}
                            rx={10}
                            fill={palette.fill}
                            stroke={isSelected ? '#557DEB' : palette.stroke}
                            strokeWidth={isSelected ? 2 : 1.5}
                            className="transition-colors duration-150"
                          />
                          <text
                            x={12}
                            y={21}
                            fill={palette.text}
                            fontSize="12"
                            fontWeight="600"
                            fontFamily="JetBrains Mono, ui-monospace, monospace"
                          >
                            {shortLabel(item.node.label, 22)}
                          </text>
                          <text
                            x={12}
                            y={39}
                            fill="#81869A"
                            fontSize="10"
                            fontFamily="JetBrains Mono, ui-monospace, monospace"
                          >
                            {shortLabel(
                              `${item.node.kind}${item.depth !== null ? ` · d${item.depth}` : ''} · ${item.node.file_path}`,
                              28,
                            )}
                          </text>
                          <title>{`${item.node.node_id} (${item.node.kind}) — drag or click`}</title>
                        </g>
                      );
                    })}
                  </g>
                </svg>
              )}
            </div>

            <div className="rounded-[12px] border border-line bg-raised p-4">
              {selected ? (
                <div key={selected.node.node_id} className="animate-scale-in space-y-3 text-xs">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="font-mono text-sm font-semibold text-ink">
                        {selected.node.label}
                      </p>
                      <p className="mt-0.5 break-all font-mono text-[11px] text-muted">
                        {selected.node.file_path}
                      </p>
                    </div>
                    <Badge tone={rolePalette[selected.role].badge}>
                      {rolePalette[selected.role].label}
                    </Badge>
                  </div>

                  <div className="flex flex-wrap gap-2 text-[11px] text-muted">
                    <span className="rounded-md border border-line bg-surface px-2 py-0.5">
                      {selected.node.kind}
                    </span>
                    {selected.depth !== null ? (
                      <span className="rounded-md border border-line bg-surface px-2 py-0.5">
                        depth {selected.depth}
                      </span>
                    ) : null}
                  </div>

                  <div>
                    <p className="text-xs font-semibold text-ink">
                      Dependents ({selectedIncoming.length})
                    </p>
                    {selectedIncoming.length === 0 ? (
                      <p className="mt-1 text-muted">None observed.</p>
                    ) : (
                      <ul className="mt-1.5 space-y-1">
                        {selectedIncoming.slice(0, 8).map((edge, i) => (
                          <li key={i} className="truncate font-mono text-[11px] text-ink">
                            ← {edge.source} <span className="text-muted">({edge.relation})</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div>
                    <p className="text-xs font-semibold text-ink">
                      Dependencies ({selectedOutgoing.length})
                    </p>
                    {selectedOutgoing.length === 0 ? (
                      <p className="mt-1 text-muted">None observed.</p>
                    ) : (
                      <ul className="mt-1.5 space-y-1">
                        {selectedOutgoing.slice(0, 8).map((edge, i) => (
                          <li key={i} className="truncate font-mono text-[11px] text-ink">
                            → {edge.target} <span className="text-muted">({edge.relation})</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              ) : (
                <div className="space-y-2 text-xs text-muted">
                  <p className="font-semibold text-ink">Node inspector</p>
                  <p className="leading-relaxed">
                    Drag nodes to test spring physics, or click any node to inspect its blast
                    radius, downstream dependents, and upstream dependencies.
                  </p>
                  {cycles.length > 0 ? (
                    <div className="mt-3 rounded-[10px] border border-[#FECACA] bg-[#FEF2F2] p-2.5 text-[11px] text-risk-high">
                      <p className="font-semibold">Cycles detected ({cycles.length})</p>
                      <ul className="mt-1 space-y-1 font-mono">
                        {cycles.slice(0, 3).map((cycle, idx) => (
                          <li key={idx} className="truncate">
                            {cycle.join(' → ')}
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </Panel>
  );
}
