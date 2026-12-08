"use client";

import { useEffect, useRef } from "react";
import type { ReviewStatus } from "../lib/review";
import { labels } from "../lib/review";

const nodes = [
  { status: "confirmed", x: 456, y: 101, color: "#adf6cc" },
  { status: "unclear", x: 538, y: 240, color: "#ffd59b" },
  { status: "missing", x: 405, y: 345, color: "#ff9db0" },
] as const;

const width = 640;
const height = 430;
const cx = 378;
const cy = 214;

function renderMap(canvas: HTMLCanvasElement) {
  const scale = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = width * scale;
  canvas.height = height * scale;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.scale(scale, scale);
  const turn = Math.PI * 2;
  const ring = (major: number, minor: number, rotation: number, color: string) => {
    ctx.beginPath();
    ctx.ellipse(cx, cy, major, minor, rotation, 0, turn);
    ctx.strokeStyle = color;
    ctx.stroke();
  };

  const backdrop = ctx.createRadialGradient(cx, cy, 16, cx, cy, 216);
  backdrop.addColorStop(0, "#765cff2a");
  backdrop.addColorStop(0.55, "#7456ff16");
  backdrop.addColorStop(1, "#7456ff00");
  ctx.fillStyle = backdrop;
  ctx.fillRect(0, 0, width, height);

  ring(179, 173, 0, "#c4b4ff22");
  ring(167, 160, 0, "#b59dff49");
  ring(139, 127, 0.28, "#cdbdff3a");
  ring(163, 69, 0.42, "#a88cff53");
  ring(163, 69, -0.49, "#afa0ff34");
  ring(64, 64, 0, "#c7b0ff58");

  for (let i = 0; i < 144; i++) {
    const angle = i / 144 * turn;
    const radius = 173 + (i % 12 === 0 ? 12 : i % 3 === 0 ? 6 : 3);
    ctx.beginPath();
    ctx.moveTo(cx + Math.cos(angle) * 172, cy + Math.sin(angle) * 167);
    ctx.lineTo(cx + Math.cos(angle) * radius, cy + Math.sin(angle) * (radius - 5));
    ctx.strokeStyle = i % 12 === 0 ? "#dbccff86" : "#b6a3ff43";
    ctx.stroke();
  }

  for (let lane = 0; lane < 8; lane++) {
    for (let i = 0; i < 39; i++) {
      const angle = i / 39 * turn + lane * 0.081;
      const variance = Math.sin(i * 19.63 + lane * 8.143);
      const radius = 74 + lane * 10 + variance * 13;
      const x = cx + Math.cos(angle) * radius;
      const y = cy + Math.sin(angle) * radius * 0.91;
      ctx.beginPath();
      ctx.arc(x, y, i % 9 === 0 ? 1.35 : 0.62, 0, turn);
      ctx.fillStyle = i % 13 === 0 ? "#e9d7ffad" : "#b69cf34f";
      ctx.fill();
    }
  }

  for (const [index, node] of nodes.entries()) {
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.bezierCurveTo(cx + 92 - index * 46, cy - 92 + index * 80, node.x - 38, node.y, node.x, node.y);
    const gradient = ctx.createLinearGradient(cx, cy, node.x, node.y);
    gradient.addColorStop(0, "#ccbaff46");
    gradient.addColorStop(1, node.color + "ab");
    ctx.strokeStyle = gradient;
    ctx.lineWidth = 1.2;
    ctx.stroke();
  }

  const center = ctx.createRadialGradient(cx, cy, 3, cx, cy, 50);
  center.addColorStop(0, "#2d234a");
  center.addColorStop(1, "#14111fd9");
  ctx.fillStyle = center;
  ctx.beginPath();
  ctx.arc(cx, cy, 49, 0, turn);
  ctx.fill();
  ctx.strokeStyle = "#d9ccff83";
  ctx.stroke();

  ctx.font = '600 24px "Space Grotesk", system-ui, sans-serif';
  ctx.textAlign = "center";
  ctx.fillStyle = "#efe8ff";
  ctx.fillText("❞", cx, cy + 4);
  ctx.font = '10px "IBM Plex Mono", monospace';
  ctx.fillStyle = "#d0c5e8";
  ctx.fillText("SOURCE", cx, cy + 23);
}

export function EvidenceMap({
  counts,
  onSelect,
}: {
  counts: Record<ReviewStatus, number>;
  onSelect: (status: ReviewStatus) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    let active = true;
    function draw() {
      if (active && canvas.current) renderMap(canvas.current);
    }
    draw();
    document.fonts?.ready.then(draw);
    return () => { active = false; };
  }, []);

  return <div className="evidence-map" role="group" aria-label="Sample brief evidence map">
    <canvas ref={canvas} aria-hidden="true" />
    <span className="orbit-guide" aria-hidden="true" />
    {nodes.map(node => <button
      className={"evidence-node " + node.status}
      key={node.status}
      style={{left: node.x / width * 100 + "%", top: node.y / height * 100 + "%"}}
      type="button"
      onClick={() => onSelect(node.status)}
      aria-label={`${labels[node.status]}: ${counts[node.status]} sample ${counts[node.status] === 1 ? "requirement" : "requirements"}`}
    >
      <span className="node-dot" aria-hidden="true" />
      <span className="node-label">{labels[node.status]} <strong>{counts[node.status]}</strong></span>
    </button>)}
  </div>;
}
