"use client";
import { useState } from "react";
import { Focus, Minus, Plus } from "lucide-react";
import type { Graph } from "../lib/api";

function readable(s: string) {
  return s.replaceAll("_", " ");
}
export function Atlas({ graph }: { graph?: Graph }) {
  const [choice, select] = useState("");
  const [filter, show] = useState("");
  const [scale, zoom] = useState(1);
  if (!graph?.nodes.length) return <p>No relationships were recorded.</p>;
  const { nodes } = graph;
  const edges = graph.edges.map((e) =>
    Array.isArray(e)
      ? { source: e[0], target: e[1], label: "related", provenance: undefined }
      : e,
  );
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const filtered = nodes.filter((n) => !filter || n.type === filter);
  const focus =
    filtered.find((n) => n.id === choice) || filtered[0] || nodes[0];
  const connected = edges.filter(
    (e) => e.source === focus.id || e.target === focus.id,
  );
  // Lay out one hop at a time. Even a dense form remains discoverable in the list.
  const neighbours = connected.map((e) => ({
    e,
    node: byId.get(e.source === focus.id ? e.target : e.source),
  }));
  const height = Math.max(220, neighbours.length * 82 + 30);
  const centre = height / 2;
  const name = (id: string) => byId.get(id)?.label || id;
  function choose(id: string) {
    select(id);
    show("");
  }
  return (
    <section className="atlas">
      <div className="eyebrow">Context relationships</div>
      <h2>AEGIS Atlas</h2>
      <p>
        {nodes.length} nodes · {edges.length} relationships ·{" "}
        {graph.version || "Legacy record"}
      </p>
      <div className="atlas-tools">
        <label>
          Explore by type
          <select
            value={filter}
            onChange={(e) => {
              show(e.target.value);
              select("");
            }}
          >
            <option value="">All observations</option>
            {Array.from(new Set(nodes.map((n) => n.type))).map((t) => (
              <option value={t} key={t}>
                {readable(t)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Selected observation
          <select value={focus.id} onChange={(e) => select(e.target.value)}>
            {filtered.map((n) => (
              <option value={n.id} key={n.id}>
                {n.label} · {n.id}
              </option>
            ))}
          </select>
        </label>
        <div className="magnify">
          <button
            aria-label="Zoom out"
            disabled={scale <= 0.8}
            onClick={() => zoom(+(scale - 0.2).toFixed(1))}
          >
            <Minus size={18} />
          </button>
          <button
            aria-label="Reset graph"
            onClick={() => {
              zoom(1);
              choose(nodes[0].id);
            }}
          >
            <Focus size={18} />
          </button>
          <button
            aria-label="Zoom in"
            disabled={scale >= 1.6}
            onClick={() => zoom(+(scale + 0.2).toFixed(1))}
          >
            <Plus size={18} />
          </button>
        </div>
      </div>
      <div
        className="viewport"
        role="region"
        aria-label="Selected node and neighbours"
        tabIndex={0}
      >
        <div
          style={{ width: 640 * scale, height: height * scale, margin: "auto" }}
        >
          <div
            style={{
              width: 640,
              height,
              transform: "scale(" + scale + ")",
              transformOrigin: "0 0",
              position: "relative",
            }}
          >
            <svg width="640" height={height} aria-hidden="true">
              {neighbours.map(({ e }, i) => {
                const y = centre + (i - (neighbours.length - 1) / 2) * 82;
                const sign = e.source === focus.id ? 1 : -1;
                return (
                  <g
                    key={i}
                    stroke={e.label === "conflicts" ? "#ffb88b" : "#8ecaf8"}
                    fill="none"
                  >
                    <path
                      d={`M206 ${centre}C315 ${centre} 270 ${y} 358 ${y}H434`}
                    />
                    <path
                      d={`M397 ${y - 5}l${sign * 6} 5l${-sign * 6} 5`}
                      strokeWidth={2}
                    />
                    <text
                      stroke="none"
                      fill="currentColor"
                      x="425"
                      textAnchor="end"
                      y={y - 12}
                      fontSize="13"
                    >
                      {readable(e.label || "related")}
                    </text>
                  </g>
                );
              })}
            </svg>
            <div style={{ top: centre }} className="vertex selected">
              <small>{focus.type}</small>
              <strong>{focus.label}</strong>
            </div>
            {neighbours.map(
              ({ node }, i) =>
                node && (
                  <button
                    className="vertex"
                    key={i}
                    style={{
                      top: centre + (i - (neighbours.length - 1) / 2) * 82,
                    }}
                    onClick={() => choose(node.id)}
                  >
                    <small>{node.type}</small>
                    <strong>{node.label}</strong>
                  </button>
                ),
            )}
          </div>
        </div>
      </div>
      <div aria-live="polite" className="provenance">
        <strong>{focus.label}</strong> · {focus.id}
        <p>
          {readable(focus.source || "Source unavailable")} ·{" "}
          {readable(focus.quality || "Quality unavailable")} ·{" "}
          {focus.observed_at
            ? new Date(focus.observed_at).toLocaleString()
            : "Time unavailable"}
        </p>
        {focus.limitations?.join(" ")}
        {!connected.length && <p>No links recorded for this observation.</p>}
      </div>
      <details>
        <summary>All observations and relationships</summary>
        <ol>
          {nodes.map((n) => (
            <li key={n.id}>
              <button onClick={() => choose(n.id)}>{n.label}</button> · {n.id} ·{" "}
              {n.source} · {n.quality} · {n.scope} {n.limitations?.join(" ")}
            </li>
          ))}
        </ol>
        <ul>
          {edges.map((e, i) => (
            <li key={i}>
              {name(e.source)} → {readable(e.label || "related")} →{" "}
              {name(e.target)}
              {e.provenance && (
                <small>
                  {" "}
                  · {e.provenance.id} · {e.provenance.source} ·{" "}
                  {e.provenance.quality} · {e.provenance.observed_at} ·{" "}
                  {e.provenance.limitations?.join(" ")}
                </small>
              )}
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}
