"use client";

import { useEffect, useRef, useState } from "react";
import type { MouseEvent as ReactMouseEvent, PointerEvent as ReactPointerEvent } from "react";
import type { BackendUserOut } from "../lib/api";

interface LandingHomeProps {
  currentUser: BackendUserOut | null;
  demoPending: boolean;
  onDemo: () => void;
  onLogin: () => void;
  onSignup: () => void;
  onLogout: () => void;
  onOpenProjects: () => void;
}

function TypewriterText({
  text,
  active,
  delayMs = 0,
  speedMs = 20,
  as = "p",
}: {
  text: string;
  active: boolean;
  delayMs?: number;
  speedMs?: number;
  as?: "h2" | "p";
}) {
  const [count, setCount] = useState(0);
  const startedRef = useRef(false);

  useEffect(() => {
    if (!active || startedRef.current) return;
    startedRef.current = true;
    let intervalId: ReturnType<typeof setInterval> | null = null;
    const timeoutId = setTimeout(() => {
      let current = 0;
      intervalId = setInterval(() => {
        current += 1;
        setCount(current);
        if (current >= text.length && intervalId) {
          clearInterval(intervalId);
        }
      }, speedMs);
    }, delayMs);

    return () => {
      clearTimeout(timeoutId);
      if (intervalId) clearInterval(intervalId);
    };
  }, [active, delayMs, speedMs, text.length]);

  const typing = active && count < text.length;
  const Tag = as;

  return (
    <Tag className="lh-tw-block">
      <span>{text.slice(0, count)}</span>
      {typing && <span className="lh-tw-caret" aria-hidden="true" />}
      <span className="lh-tw-ghost" aria-hidden="true">
        {text.slice(count)}
      </span>
    </Tag>
  );
}

function StepRow({
  flip = false,
  stepNum,
  title,
  desc,
  children,
}: {
  flip?: boolean;
  stepNum: string;
  title: string;
  desc: string;
  children: React.ReactNode;
}) {
  const rowRef = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const el = rowRef.current;
    if (!el) return;
    const observer = new IntersectionObserver(
      entries => {
        if (entries.some(e => e.isIntersecting)) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { threshold: 0.25 },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const titleDuration = title.length * 26 + 80;

  return (
    <div ref={rowRef} className={"lh-step-row" + (flip ? " flip" : "")}>
      <div className="lh-step-copy">
        <div className="lh-step-num">{stepNum}</div>
        <TypewriterText as="h2" text={title} active={visible} speedMs={26} />
        <TypewriterText as="p" text={desc} active={visible} delayMs={titleDuration} speedMs={13} />
      </div>
      <div className="lh-step-stage">{children}</div>
    </div>
  );
}

function attachMagnet(e: ReactMouseEvent<HTMLElement>) {
  const el = e.currentTarget;
  const rect = el.getBoundingClientRect();
  const dx = (e.clientX - (rect.left + rect.width / 2)) * 0.22;
  const dy = (e.clientY - (rect.top + rect.height / 2)) * 0.22;
  el.style.transform = `translate(${dx}px, ${dy}px)`;
}

function resetMagnet(e: ReactMouseEvent<HTMLElement>) {
  e.currentTarget.style.transform = "translate(0px, 0px)";
}

export function LandingHome({
  currentUser,
  demoPending,
  onDemo,
  onLogin,
  onSignup,
  onLogout,
  onOpenProjects,
}: LandingHomeProps) {
  const tiltCardRef = useRef<HTMLDivElement>(null);
  const compareBoxRef = useRef<HTMLDivElement>(null);
  const [comparePct, setComparePct] = useState(50);
  const draggingRef = useRef(false);

  function handleTiltMove(e: ReactPointerEvent<HTMLDivElement>) {
    const card = tiltCardRef.current;
    if (!card) return;
    const r = e.currentTarget.getBoundingClientRect();
    const px = (e.clientX - r.left) / r.width;
    const py = (e.clientY - r.top) / r.height;
    card.style.transform = `rotateX(${(0.5 - py) * 14}deg) rotateY(${(px - 0.5) * 16}deg)`;
    card.style.setProperty("--sx", `${px * 100}%`);
    card.style.setProperty("--sy", `${py * 100}%`);
  }

  function handleTiltLeave() {
    if (tiltCardRef.current) {
      tiltCardRef.current.style.transform = "rotateX(0deg) rotateY(0deg)";
    }
  }

  function updateCompare(clientX: number) {
    const box = compareBoxRef.current;
    if (!box) return;
    const r = box.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (clientX - r.left) / r.width));
    setComparePct(ratio * 100);
  }

  return (
    <div className="landing-root">
      {/* Minimal Top Header (No Bar) */}
      <div className="lh-topbar-wrap">
        <header className="lh-topbar">
          <button type="button" className="lh-brand" onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}>
            <span className="lh-brand-mark" aria-hidden="true">❞</span>
            <span>Brief<strong>Ready</strong></span>
          </button>

          <div className="lh-auth-btns">
            {currentUser ? (
              <>
                <span className="lh-user-chip" title={currentUser.email}>{currentUser.email}</span>
                <button
                  type="button"
                  className="lh-btn primary"
                  onClick={onOpenProjects}
                  onMouseMove={attachMagnet}
                  onMouseLeave={resetMagnet}
                >
                  Open Projects →
                </button>
                <button
                  type="button"
                  className="lh-btn"
                  onClick={onLogout}
                  onMouseMove={attachMagnet}
                  onMouseLeave={resetMagnet}
                >
                  Sign out
                </button>
              </>
            ) : (
              <>
                <div className="demo-btn-wrap">
                  <button
                    type="button"
                    className="lh-btn"
                    onClick={onDemo}
                    disabled={demoPending}
                    onMouseMove={attachMagnet}
                    onMouseLeave={resetMagnet}
                    title="Sign into premade demo account (judge-demo@briefready.app)"
                  >
                    {demoPending ? "Signing in…" : "Demo"}
                  </button>
                  {demoPending && (
                    <div className="demo-wakeup-box demo-wakeup-popover" role="status" aria-live="polite">
                      <span className="demo-wakeup-dot" aria-hidden="true" />
                      <span>It may take 20–30s for the database to wake up, please stay here.</span>
                    </div>
                  )}
                </div>
                <button
                  type="button"
                  className="lh-btn"
                  onClick={onLogin}
                  onMouseMove={attachMagnet}
                  onMouseLeave={resetMagnet}
                >
                  Log in
                </button>
                <button
                  type="button"
                  className="lh-btn primary"
                  onClick={onSignup}
                  onMouseMove={attachMagnet}
                  onMouseLeave={resetMagnet}
                >
                  Sign up
                </button>
              </>
            )}
          </div>
        </header>
      </div>

      <main className="lh-main">
        {/* Hero */}
        <section className="lh-hero">
          <div className="lh-badge-live">
            <span className="lh-pulse-ring" aria-hidden="true" />
            Built for freelancers, designers &amp; agencies
          </div>

          <h1 className="lh-hero-title">
            <span className="lh-word" style={{ animationDelay: "0.04s" }}>Turn</span>{" "}
            <span className="lh-word" style={{ animationDelay: "0.10s" }}>messy</span>{" "}
            <span className="lh-word" style={{ animationDelay: "0.16s" }}>emails</span>
            <br />
            <span className="lh-word" style={{ animationDelay: "0.22s" }}>into</span>{" "}
            <span className="lh-word lh-grad-text" style={{ animationDelay: "0.28s" }}>crystal-clear</span>{" "}
            <span className="lh-word lh-grad-text" style={{ animationDelay: "0.34s" }}>briefs.</span>
          </h1>

          <p className="lh-hero-sub">
            Drop in what your client wrote. Our AI model pulls out every promise, catches vague requests, and keeps all client work private.
          </p>

          <div className="lh-hero-cta">
            <button
              type="button"
              className="lh-btn primary"
              onClick={currentUser ? onOpenProjects : onDemo}
              disabled={demoPending}
              onMouseMove={attachMagnet}
              onMouseLeave={resetMagnet}
            >
              {currentUser ? "Go to My Projects →" : demoPending ? "Opening Demo…" : "Try Instant Demo →"}
            </button>
            <button
              type="button"
              className="lh-btn"
              onClick={onOpenProjects}
              onMouseMove={attachMagnet}
              onMouseLeave={resetMagnet}
            >
              Open Projects
            </button>
          </div>

          {!currentUser && demoPending && (
            <div className="demo-wakeup-box" role="status" aria-live="polite">
              <span className="demo-wakeup-dot" aria-hidden="true" />
              <span>It may take 20–30s for the database to wake up, please stay here.</span>
            </div>
          )}

          <div
            className="lh-tilt-stage"
            onPointerMove={handleTiltMove}
            onPointerLeave={handleTiltLeave}
          >
            <div className="lh-tilt-card" ref={tiltCardRef}>
              <div className="lh-tilt-shine" />
              <div className="lh-tilt-row">
                <span className="lh-tilt-label">Move your cursor here · Client message</span>
                <span className="lh-pill mint">Linked to exact words</span>
              </div>
              <p className="lh-tilt-quote">
                “Hey! We need a <span className="lh-hl-mint">client portal with email sign-in</span> and make sure it loads{" "}
                <span className="lh-hl-amber">super fast</span>. We’ll pick a launch date next week.”
              </p>
            </div>
          </div>
        </section>
      </main>

      {/* Kinetic Marquee Banner */}
      <section className="lh-ribbon-section" aria-hidden="true">
        <div className="lh-ribbon-track">
          <span>CUT THE NOISE.</span>
          <span className="lh-ribbon-outline">CAPTURE THE INTENT.</span>
          <span>EXECUTE WITH CLARITY.</span>
          <span className="lh-ribbon-outline">CUT THE NOISE.</span>
          <span>CAPTURE THE INTENT.</span>
          <span className="lh-ribbon-outline">EXECUTE WITH CLARITY.</span>
          <span>CUT THE NOISE.</span>
          <span className="lh-ribbon-outline">CAPTURE THE INTENT.</span>
          <span>EXECUTE WITH CLARITY.</span>
          <span className="lh-ribbon-outline">CUT THE NOISE.</span>
          <span>CAPTURE THE INTENT.</span>
          <span className="lh-ribbon-outline">EXECUTE WITH CLARITY.</span>
        </div>
      </section>

      <main className="lh-main">
        {/* Scroll Typewriter Steps 01 - 04 */}
        <section className="lh-steps-wrap" id="steps" aria-label="How BriefReady works">
          <StepRow
            stepNum="01 · Messy inbox"
            title="Drop in the raw client email."
            desc="Paste emails, chat notes, or messy ideas. Their original words stay saved untouched so you always have proof."
          >
            <div className="lh-stage-box">
              <div className="lh-chaos-stack">
                <div className="lh-note-card n1">
                  <span className="lh-pill mint">Client Note</span>
                  <strong>“Need email sign-in portal”</strong>
                  <span className="lh-note-sub">Buried in paragraph one of their email.</span>
                </div>
                <div className="lh-note-card n2">
                  <span className="lh-pill amber">Vague Note</span>
                  <strong>“Make it feel super fast”</strong>
                  <span className="lh-note-sub">Means something different to everyone.</span>
                </div>
                <div className="lh-note-card n3">
                  <span className="lh-pill rose">Unspoken</span>
                  <strong>“Launch date next week?”</strong>
                  <span className="lh-note-sub">No real deadline or clear scope yet.</span>
                </div>
              </div>
            </div>
          </StepRow>

          <StepRow
            flip
            stepNum="02 · AI scans words"
            title="Our AI model checks every line."
            desc="A quick sweep finds real promises, spots vague wishes, and flags missing decisions before work begins."
          >
            <div className="lh-stage-box">
              <div className="lh-scan-beam" aria-hidden="true" />
              <span className="lh-pill lav">AI model reading…</span>
              <div className="lh-scan-email">
                “Hey! We need a <span className="lh-hl-mint">client portal with email sign-in</span> and a dashboard that loads{" "}
                <span className="lh-hl-amber">super fast</span>. We’ll pick a launch date next week.”
              </div>
            </div>
          </StepRow>

          <StepRow
            stepNum="03 · Snaps into clarity"
            title="Scattered notes turn into a clear plan."
            desc="See what’s agreed, what questions to ask the client, and what still needs confirmation."
          >
            <div className="lh-stage-box">
              <div className="lh-clarity-row">
                <div>
                  <strong>Email sign-in portal</strong>
                  <span className="lh-c-sub">Matched straight to the client’s message</span>
                </div>
                <span className="lh-pill mint">Agreed</span>
              </div>
              <div className="lh-clarity-row">
                <div>
                  <strong>Dashboard speed</strong>
                  <span className="lh-c-sub">Ask: “What loading speed feels fast enough?”</span>
                </div>
                <span className="lh-pill amber">Clarify</span>
              </div>
              <div className="lh-clarity-row">
                <div>
                  <strong>Launch date</strong>
                  <span className="lh-c-sub">Ask: “When do you want to go live?”</span>
                </div>
                <span className="lh-pill rose">Missing</span>
              </div>
            </div>
          </StepRow>

          <StepRow
            flip
            stepNum="04 · Private & locked"
            title="Safe for confidential client work."
            desc="Under NDA? Every project belongs strictly to your account and stays locked away in storage."
          >
            <div className="lh-stage-box lh-vault-stage">
              <div className="lh-orbital-lock">
                <div className="lh-ring" />
                <div className="lh-ring inner" />
                <span aria-hidden="true">🔒</span>
              </div>
              <strong>Private to your account</strong>
              <span className="lh-v-sub">Only you can open your client requests and briefs when signed in.</span>
              <span className="lh-pill mint">NDA Friendly</span>
            </div>
          </StepRow>
        </section>

        {/* Draggable Before / After Slider */}
        <section className="lh-section-block">
          <div className="lh-section-head">
            <div className="lh-kicker">Catch extra work early</div>
            <h2>Drag to compare old vs. new emails.</h2>
            <p>When a client sneaks in new requests a week later, slide all the way across to see what changed.</p>
          </div>

          <div className="lh-compare-wrap">
            <div
              className="lh-compare-box"
              ref={compareBoxRef}
              onPointerDown={e => {
                draggingRef.current = true;
                e.currentTarget.setPointerCapture(e.pointerId);
                updateCompare(e.clientX);
              }}
              onPointerMove={e => {
                if (draggingRef.current) updateCompare(e.clientX);
              }}
              onPointerUp={e => {
                draggingRef.current = false;
                if (e.currentTarget.hasPointerCapture(e.pointerId)) {
                  e.currentTarget.releasePointerCapture(e.pointerId);
                }
              }}
              onPointerCancel={() => {
                draggingRef.current = false;
              }}
            >
              <div className="lh-compare-layer before">
                <span className="lh-pill amber">Week 1 · Original Email</span>
                <h3>“Just a simple portal with email login.”</h3>
                <p>No mention of Google sign-in, and the launch date was “sometime next week.”</p>
              </div>
              <div
                className="lh-compare-layer after"
                style={{ clipPath: `inset(0 0 0 ${comparePct}%)` }}
              >
                <span className="lh-pill mint">Week 2 · What Changed</span>
                <h3>+ Added Google sign-in · Launch set to May 15</h3>
                <p>BriefReady highlights the new work immediately so you can update your quote before building.</p>
              </div>
              <div className="lh-compare-handle" style={{ left: `${comparePct}%` }}>
                <div className="lh-compare-knob">⇄</div>
              </div>
            </div>
          </div>
        </section>

        {/* Finale */}
        <section className="lh-finale">
          <h2>
            Clear scope.
            <br />
            <span className="lh-grad-text">Zero surprises.</span>
          </h2>
          <p>
            Jump straight into the live app with one click using our demo account, or create your own private workspace.
          </p>
          <div className="lh-hero-cta">
            <button
              type="button"
              className="lh-btn primary"
              onClick={currentUser ? onOpenProjects : onDemo}
              disabled={demoPending}
              onMouseMove={attachMagnet}
              onMouseLeave={resetMagnet}
            >
              {currentUser ? "Go to My Projects →" : demoPending ? "Opening Demo…" : "Try Instant Demo →"}
            </button>
            <button
              type="button"
              className="lh-btn"
              onClick={onOpenProjects}
              onMouseMove={attachMagnet}
              onMouseLeave={resetMagnet}
            >
              Open Projects
            </button>
          </div>
          {!currentUser && demoPending && (
            <div className="demo-wakeup-box" role="status" aria-live="polite">
              <span className="demo-wakeup-dot" aria-hidden="true" />
              <span>It may take 20–30s for the database to wake up, please stay here.</span>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
