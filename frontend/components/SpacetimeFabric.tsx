"use client";

import { useEffect, useRef } from "react";

interface Well {
  x: number;
  y: number;
  radius: number;
  strength: number;
}

export function SpacetimeFabric({ active }: { active: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    if (!active) return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let rafId = 0;
    let width = 0;
    let height = 0;
    let dpr = 1;

    const pointer = { x: -9999, y: -9999, down: false, pulse: 0 };
    let hoveredEl: Element | null = null;
    let cachedElements: HTMLElement[] = [];
    let lastScan = 0;

    function resize() {
      if (!canvas || !ctx) return;
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function scanElements(now: number) {
      if (now - lastScan < 250 && cachedElements.length > 0) return;
      lastScan = now;
      cachedElements = Array.from(
        document.querySelectorAll<HTMLElement>(
          ".tile, .nav.active, .tab.active, .metric, .shortcut, .project-card, .brand-mark, .btn.primary, .lh-brand-mark, .lh-btn.primary, .lh-tilt-card, .lh-stage-box",
        ),
      );
    }

    function onPointerMove(e: PointerEvent) {
      pointer.x = e.clientX;
      pointer.y = e.clientY;
      hoveredEl = document.elementFromPoint(e.clientX, e.clientY)?.closest(
        ".tile, .nav, .tab, .metric, .shortcut, .project-card, .brand-mark, .btn, .lh-brand-mark, .lh-btn, .lh-tilt-card, .lh-stage-box",
      ) ?? null;
    }

    function onPointerDown() {
      pointer.down = true;
      pointer.pulse = 1;
    }

    function onPointerUp() {
      pointer.down = false;
    }

    function onPointerLeave() {
      pointer.x = -9999;
      pointer.y = -9999;
      hoveredEl = null;
    }

    resize();
    window.addEventListener("resize", resize);
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    window.addEventListener("pointerdown", onPointerDown, { passive: true });
    window.addEventListener("pointerup", onPointerUp, { passive: true });
    document.addEventListener("mouseleave", onPointerLeave);

    const spacing = 36;
    const step = 12;

    function deform(px: number, py: number, wells: Well[]): [number, number, number] {
      let dx = 0;
      let dy = 0;
      let energy = 0;

      for (let i = 0; i < wells.length; i++) {
        const w = wells[i];
        const vx = w.x - px;
        const vy = w.y - py;
        const distSq = vx * vx + vy * vy;
        const rSq = w.radius * w.radius;
        if (distSq > rSq * 4) continue;

        const falloff = Math.exp(-distSq / rSq);
        const pull = w.strength * falloff;
        const dist = Math.sqrt(distSq) + 1;
        // Pull grid vertices inward toward the mass center to create a spacetime dip.
        dx += (vx / dist) * pull;
        dy += (vy / dist) * pull + pull * 0.28;
        energy += falloff * (w.strength / 28);
      }

      return [px + dx, py + dy, Math.min(1, energy)];
    }

    function frame(now: number) {
      if (!ctx) return;
      scanElements(now);
      pointer.pulse *= 0.92;

      const wells: Well[] = [];
      for (let i = 0; i < cachedElements.length; i++) {
        const el = cachedElements[i];
        if (!el.isConnected) continue;
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) continue;
        if (rect.bottom < -80 || rect.top > height + 80) continue;

        const isActive = el.classList.contains("active");
        const isTile = el.classList.contains("tile") || el.classList.contains("brand-mark");
        const isHovered = hoveredEl === el || (hoveredEl !== null && el.contains(hoveredEl));

        let strength = isTile ? 13 : isActive ? 16 : 11;
        if (isHovered) strength += pointer.down ? 16 : 9;

        wells.push({
          x: rect.left + rect.width / 2,
          y: rect.top + rect.height / 2,
          radius: Math.max(46, Math.min(115, Math.max(rect.width, rect.height) * 0.72)),
          strength,
        });
      }

      if (hoveredEl && !cachedElements.includes(hoveredEl as HTMLElement)) {
        const rect = hoveredEl.getBoundingClientRect();
        if (rect.width > 0 && rect.height > 0) {
          wells.push({
            x: rect.left + rect.width / 2,
            y: rect.top + rect.height / 2,
            radius: Math.max(54, Math.min(110, Math.max(rect.width, rect.height) * 0.75)),
            strength: pointer.down ? 24 : 16,
          });
        }
      }

      if (pointer.x > -1000) {
        wells.push({
          x: pointer.x,
          y: pointer.y,
          radius: 75 + pointer.pulse * 40,
          strength: 12 + (pointer.down ? 14 : 0) + pointer.pulse * 12,
        });
      }

      ctx.clearRect(0, 0, width, height);

      const cols = Math.ceil(width / spacing) + 2;
      const rows = Math.ceil(height / spacing) + 2;

      // Draw subtle gravity-well glow halos beneath elements.
      for (let i = 0; i < wells.length; i++) {
        const w = wells[i];
        const grad = ctx.createRadialGradient(w.x, w.y, 2, w.x, w.y, w.radius * 1.15);
        grad.addColorStop(0, `rgba(124, 102, 255, ${Math.min(0.2, w.strength * 0.007)})`);
        grad.addColorStop(1, "rgba(124, 102, 255, 0)");
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(w.x, w.y, w.radius * 1.15, 0, Math.PI * 2);
        ctx.fill();
      }

      ctx.lineWidth = 1;

      // Horizontal fabric lines.
      for (let r = 0; r < rows; r++) {
        const y0 = r * spacing;
        ctx.beginPath();
        let maxEnergy = 0;
        for (let x = 0; x <= width + step; x += step) {
          const [dx, dy, e] = deform(x, y0, wells);
          if (e > maxEnergy) maxEnergy = e;
          if (x === 0) ctx.moveTo(dx, dy);
          else ctx.lineTo(dx, dy);
        }
        ctx.strokeStyle = `rgba(138, 120, 245, ${0.11 + maxEnergy * 0.19})`;
        ctx.stroke();
      }

      // Vertical fabric lines.
      for (let c = 0; c < cols; c++) {
        const x0 = c * spacing;
        ctx.beginPath();
        let maxEnergy = 0;
        for (let y = 0; y <= height + step; y += step) {
          const [dx, dy, e] = deform(x0, y, wells);
          if (e > maxEnergy) maxEnergy = e;
          if (y === 0) ctx.moveTo(dx, dy);
          else ctx.lineTo(dx, dy);
        }
        ctx.strokeStyle = `rgba(138, 120, 245, ${0.11 + maxEnergy * 0.19})`;
        ctx.stroke();
      }

      rafId = requestAnimationFrame(frame);
    }

    rafId = requestAnimationFrame(frame);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("pointerup", onPointerUp);
      document.removeEventListener("mouseleave", onPointerLeave);
    };
  }, [active]);

  if (!active) return null;

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 0,
        pointerEvents: "none",
      }}
    />
  );
}
