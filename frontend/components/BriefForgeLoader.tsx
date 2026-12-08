"use client";

import { useEffect, useState } from "react";

export function BriefForgeLoader({
  expectedSeconds = 30,
  label = "Analyzing request…",
}: {
  expectedSeconds?: number;
  label?: string;
}) {
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    const start = performance.now();
    const id = setInterval(() => {
      setElapsed((performance.now() - start) / 1000);
    }, 100);
    return () => clearInterval(id);
  }, []);

  const ratio = elapsed / expectedSeconds;
  const progress = Math.min(96, Math.round((1 - Math.exp(-ratio * 1.8)) * 96));

  return (
    <div className="forge-loader" role="status" aria-live="polite">
      <div className="forge-stage">
        <svg className="forge-orbit" viewBox="0 0 180 120" aria-hidden="true">
          <defs>
            <radialGradient id="forge-glow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="var(--hero-accent)" stopOpacity="0.45" />
              <stop offset="100%" stopColor="var(--hero-accent)" stopOpacity="0" />
            </radialGradient>
          </defs>
          <circle cx="90" cy="60" r="46" fill="url(#forge-glow)" />
          <circle className="forge-ring outer" cx="90" cy="60" r="48" />
          <circle className="forge-ring inner" cx="90" cy="60" r="32" />
          <g className="forge-satellites">
            <circle className="forge-node confirmed-dot" cx="90" cy="12" r="4.5" />
            <circle className="forge-node unclear-dot" cx="138" cy="60" r="4" />
            <circle className="forge-node missing-dot" cx="42" cy="60" r="4" />
          </g>
          <g className="forge-shards">
            <rect className="forge-shard s1" x="14" y="28" width="22" height="6" rx="3" />
            <rect className="forge-shard s2" x="144" y="84" width="24" height="6" rx="3" />
            <rect className="forge-shard s3" x="18" y="82" width="18" height="6" rx="3" />
          </g>
          <circle className="forge-core" cx="90" cy="60" r="16" />
          <text x="90" y="65" textAnchor="middle" className="forge-mark">❞</text>
        </svg>
        <div className="forge-scan" aria-hidden="true" />
      </div>

      <div className="forge-info">
        <div className="forge-head">
          <strong>{label}</strong>
          <span className="forge-time">
            {elapsed.toFixed(1)}s / ~{expectedSeconds}s
          </span>
        </div>
        <div className="forge-bar" aria-hidden="true">
          <div className="forge-fill" style={{ width: `${progress}%` }} />
        </div>
      </div>
    </div>
  );
}
