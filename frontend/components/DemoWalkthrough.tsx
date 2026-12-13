"use client";

import { useEffect, useRef, useState } from "react";

export interface WalkthroughStep {
  id: string;
  selector?: string;
  highlightSelector?: string;
  title: string;
  description: string;
  onEnter?: () => void;
}

function sameRect(a: DOMRect | null, b: DOMRect | null): boolean {
  if (a === b) return true;
  if (!a || !b) return false;
  return (
    Math.abs(a.top - b.top) < 1 &&
    Math.abs(a.left - b.left) < 1 &&
    Math.abs(a.width - b.width) < 1 &&
    Math.abs(a.height - b.height) < 1
  );
}

export function DemoWalkthrough({
  active,
  steps,
  onComplete,
}: {
  active: boolean;
  steps: WalkthroughStep[];
  onComplete: () => void;
}) {
  const [stepIndex, setStepIndex] = useState(0);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const [highlightRect, setHighlightRect] = useState<DOMRect | null>(null);
  const stepsRef = useRef(steps);
  stepsRef.current = steps;

  const step = steps[stepIndex];

  useEffect(() => {
    if (!active) {
      setStepIndex(0);
      setRect(null);
      setHighlightRect(null);
    }
  }, [active]);

  useEffect(() => {
    if (!active) return;
    const currentStep = stepsRef.current[stepIndex];
    if (!currentStep) return;

    currentStep.onEnter?.();

    const selector = currentStep.selector;
    const highlightSelector = currentStep.highlightSelector;
    if (!selector && !highlightSelector) {
      setRect(null);
      setHighlightRect(null);
      return;
    }

    const measure = () => {
      const target = selector ? (document.querySelector(selector) as HTMLElement | null) : null;
      const nextRect = target ? target.getBoundingClientRect() : null;
      setRect(prev => (sameRect(prev, nextRect) ? prev : nextRect));

      const hlTarget = highlightSelector
        ? (document.querySelector(highlightSelector) as HTMLElement | null)
        : null;
      const nextHl = hlTarget ? hlTarget.getBoundingClientRect() : null;
      setHighlightRect(prev => (sameRect(prev, nextHl) ? prev : nextHl));
    };

    const target = selector ? (document.querySelector(selector) as HTMLElement | null) : null;
    if (target) {
      target.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
    }

    const t1 = window.setTimeout(measure, 120);
    const t2 = window.setTimeout(measure, 380);
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);

    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", measure, true);
    };
  }, [active, stepIndex]);

  useEffect(() => {
    if (!active) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onComplete();
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        if (stepIndex >= stepsRef.current.length - 1) onComplete();
        else setStepIndex(i => i + 1);
      } else if (event.key === "ArrowLeft" && stepIndex > 0) {
        event.preventDefault();
        setStepIndex(i => Math.max(0, i - 1));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [active, stepIndex, onComplete]);

  if (!active || !step) return null;

  const isLast = stepIndex === steps.length - 1;
  const pad = 10;
  const spotlightStyle =
    step.selector && rect
      ? {
          top: Math.max(8, rect.top - pad),
          left: Math.max(8, rect.left - pad),
          width: rect.width + pad * 2,
          height: rect.height + pad * 2,
        }
      : null;

  const hlPad = 5;
  const highlightStyle =
    step.highlightSelector && highlightRect
      ? {
          top: Math.max(4, highlightRect.top - hlPad),
          left: Math.max(4, highlightRect.left - hlPad),
          width: highlightRect.width + hlPad * 2,
          height: highlightRect.height + hlPad * 2,
        }
      : null;

  const vw = typeof window !== "undefined" ? window.innerWidth : 1200;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;
  const isCenteredHero = !spotlightStyle;
  const cardWidth = Math.min(isCenteredHero ? 500 : 440, vw - 32);

  let cardTop = Math.max(24, vh / 2 - 130);
  let cardLeft = Math.max(16, vw / 2 - cardWidth / 2);

  if (spotlightStyle) {
    const spaceBelow = vh - (spotlightStyle.top + spotlightStyle.height);
    const placeBelow = spaceBelow >= 240 || spotlightStyle.top < 240;
    cardTop = placeBelow
      ? Math.min(vh - 240, spotlightStyle.top + spotlightStyle.height + 16)
      : Math.max(16, spotlightStyle.top - 235);
    cardLeft = Math.min(
      vw - cardWidth - 16,
      Math.max(16, spotlightStyle.left + spotlightStyle.width / 2 - cardWidth / 2),
    );
  }

  return (
    <div className="tour-backdrop" role="dialog" aria-modal="true" aria-labelledby="tour-title">
      <svg className="tour-mask" aria-hidden="true">
        <defs>
          <mask id="tour-cutout-mask">
            <rect width="100%" height="100%" fill="white" />
            {spotlightStyle && (
              <rect
                x={spotlightStyle.left}
                y={spotlightStyle.top}
                width={spotlightStyle.width}
                height={spotlightStyle.height}
                rx={14}
                fill="black"
              />
            )}
            {highlightStyle && (
              <rect
                x={highlightStyle.left}
                y={highlightStyle.top}
                width={highlightStyle.width}
                height={highlightStyle.height}
                rx={10}
                fill="black"
              />
            )}
          </mask>
        </defs>
        <rect width="100%" height="100%" fill="rgba(6, 7, 14, 0.78)" mask="url(#tour-cutout-mask)" />
      </svg>
      {spotlightStyle && <div className="tour-spotlight" style={spotlightStyle} aria-hidden="true" />}
      {highlightStyle && <div className="tour-highlight-ring" style={highlightStyle} aria-hidden="true" />}
      <div
        className={"tour-card" + (isCenteredHero ? " tour-card-hero" : "")}
        style={{
          top: cardTop,
          left: cardLeft,
          width: cardWidth,
        }}
      >
        <div className="tour-meta">
          <span className="tour-pill">Demo walkthrough</span>
          <span className="tour-count">
            Step {stepIndex + 1} of {steps.length}
          </span>
        </div>
        <h3 id="tour-title">{step.title}</h3>
        <p>{step.description}</p>
        <div className="tour-actions">
          <button
            type="button"
            className="btn subtle tour-skip"
            onClick={onComplete}
          >
            Skip tour
          </button>
          <div className="tour-nav-btns">
            {stepIndex > 0 && (
              <button
                type="button"
                className="btn subtle"
                onClick={() => setStepIndex(i => Math.max(0, i - 1))}
              >
                Back
              </button>
            )}
            <button
              type="button"
              className="btn primary"
              onClick={() => {
                if (isLast) onComplete();
                else setStepIndex(i => i + 1);
              }}
            >
              {isLast ? "Finish tour" : "Next"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
