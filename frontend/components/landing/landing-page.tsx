"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { ArrowRight, ArrowUpRight, Menu, X } from "lucide-react";
import { IntroSplash } from "@/components/landing/intro-splash";
import { Reveal } from "@/components/landing/reveal";
import { buttonClasses } from "@/components/ui/button";
import { MarkerCircle, MarkerUnderline } from "@/components/ui/marker";
import { Wordmark } from "@/components/shared/wordmark";
import { cn } from "@/lib/utils";

const NAV_LINKS = [
  { href: "#loop", label: "The loop" },
  { href: "#capabilities", label: "Capabilities" },
  { href: "#begin", label: "Begin" },
] as const;

const WORKFLOW = [
  {
    step: "01",
    name: "Research",
    copy: "Crawls your site within robots.txt, keeping every page it scanned.",
  },
  {
    step: "02",
    name: "Evidence",
    copy: "Every claim becomes a record: source URL, excerpt and date.",
  },
  {
    step: "03",
    name: "Diagnosis",
    copy: "Findings carry severity, confidence, a root cause and a validation path.",
  },
  {
    step: "04",
    name: "Opportunities",
    copy: "Scored from confidence and effort, so the ranking is explainable.",
  },
  {
    step: "05",
    name: "Experiments",
    copy: "One opportunity becomes a hypothesis, baseline, target and guardrails.",
  },
  {
    step: "06",
    name: "Execution",
    copy: "The experiment becomes owned tasks; approval-gated work waits.",
  },
  {
    step: "07",
    name: "Measurement",
    copy: "Actual numbers by hand or CSV. Empty is never treated as zero.",
  },
  {
    step: "08",
    name: "Outcome review",
    copy: "Compare the result with the target, then record what was learned.",
  },
] as const;

const CAPABILITIES = [
  { name: "Research & evidence", copy: "A bounded crawl with provenance on every record." },
  { name: "Intelligence reports", copy: "Structured company understanding, versioned and evidence-cited." },
  { name: "Diagnostics", copy: "Lifecycle findings across discovery, acquisition, activation, conversion, retention, expansion and referral." },
  { name: "Opportunity scoring", copy: "One transparent score, adjusted by past experiment outcomes." },
  { name: "Experiments & learning", copy: "Hypothesis to outcome, with the decision history kept." },
  { name: "Execution & approvals", copy: "Tasks that cannot start until an approval is recorded." },
  { name: "Measurements & analytics", copy: "Actual versus target, plus first-party product analytics." },
  { name: "Workspaces & access", copy: "Every record is scoped to your workspace. Admin views are server-enforced." },
] as const;

/** The rotating inputs: each one is a different thing a business turns into growth. */
const PHRASES = ["INSIGHTS", "IDEAS", "ACTION", "PLANS", "AMBITION"] as const;
const HOLD_MS = 2600;
/** The word on stage while the headline enters; rotation continues from here. */
const INITIAL_PHRASE = "AMBITION";
/** Hero entrance order: TURN → word → INTO → GROWTH. */
const ENTRANCE = { turn: 0, word: 120, into: 240, growth: 400 } as const;

/**
 * Guards the brand intro against replaying during client-side navigation.
 *
 * A module-level flag (not storage) is deliberate: it survives route changes
 * inside this page load, but a full reload starts a fresh visit and shows the
 * intro again. `sessionStorage` would hide it for the whole tab session, which
 * made it look like the intro did not exist.
 */
let introShownInThisPageLoad = false;

function subscribeToReducedMotion(callback: () => void) {
  const query = window.matchMedia("(prefers-reduced-motion: reduce)");
  query.addEventListener("change", callback);
  return () => query.removeEventListener("change", callback);
}

function useReducedMotion(): boolean {
  return useSyncExternalStore(
    subscribeToReducedMotion,
    () => window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    () => false
  );
}

/**
 * Kinetic headline: the middle word rolls vertically while GROWTH stays put.
 *
 * The slot is sized by the widest phrase (every phrase stacked in one grid
 * cell), so the fixed word never shifts and no letter is clipped. Each part
 * enters in sequence once `revealed` is true. Screen readers get one static
 * label, not every phrase.
 */
function RollingHeadline({ revealed }: { revealed: boolean }) {
  const reducedMotion = useReducedMotion();
  const [index, setIndex] = useState(() => PHRASES.indexOf(INITIAL_PHRASE));
  // Flipped by GROWTH's own entrance animation ending, so the marker drawing
  // is triggered by real animation completion rather than a guessed timeout.
  const [growthSettled, setGrowthSettled] = useState(false);

  useEffect(() => {
    if (reducedMotion || !revealed) return;
    const timer = window.setInterval(() => setIndex((current) => (current + 1) % PHRASES.length), HOLD_MS);
    return () => window.clearInterval(timer);
  }, [reducedMotion, revealed]);

  const count = PHRASES.length;
  const half = Math.floor(count / 2);
  const entranceClass = (delay: number) => ({
    className: cn(revealed ? "gs-hero-enter" : "opacity-0"),
    style: { animationDelay: `${delay}ms` },
  });

  return (
    <h1 aria-label="Turn insights into growth." className="text-center font-display uppercase text-cream">
      <span aria-hidden="true" className="block text-[clamp(1.6rem,5vw,4.4rem)] leading-[0.95]">
        <span className={cn("inline-block", entranceClass(ENTRANCE.turn).className)} style={entranceClass(ENTRANCE.turn).style}>
          Turn
        </span>{" "}
        {/* Every phrase is stacked in one grid cell: the widest word sets the
            slot, so the fixed word never shifts and nothing is clipped. */}
        <span
          className={cn("relative inline-grid overflow-y-hidden align-bottom", entranceClass(ENTRANCE.word).className)}
          style={entranceClass(ENTRANCE.word).style}
        >
          {PHRASES.map((phrase) => (
            <span key={`size-${phrase}`} className="invisible col-start-1 row-start-1" aria-hidden="true">
              {phrase}
            </span>
          ))}
          {PHRASES.map((phrase, position) => {
            let offset = position - index;
            if (offset < -half) offset += count;
            if (offset > half) offset -= count;
            return (
              <span
                key={phrase}
                data-rolling-word={phrase}
                data-active={offset === 0 ? "true" : "false"}
                className="col-start-1 row-start-1 transition-[transform,opacity] duration-[650ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none"
                style={{
                  transform: `translateY(${offset * 100}%)`,
                  opacity: offset === 0 ? 1 : 0,
                }}
              >
                {phrase}
              </span>
            );
          })}
        </span>{" "}
        <span className={cn("inline-block", entranceClass(ENTRANCE.into).className)} style={entranceClass(ENTRANCE.into).style}>
          Into
        </span>
      </span>
      <span
        aria-hidden="true"
        className={cn(
          // Compact but real separation: enough for the loop's top arc, without
          // a band of empty space between the two headline lines.
          "mt-[clamp(1.5rem,0.2em,3rem)] block text-[clamp(3.9rem,16.5vw,14rem)] leading-[0.82] text-hero-red glow-red-soft",
          entranceClass(ENTRANCE.growth).className
        )}
        style={entranceClass(ENTRANCE.growth).style}
        onAnimationEnd={(event) => {
          if (event.target === event.currentTarget && event.animationName === "gs-hero-rise") {
            setGrowthSettled(true);
          }
        }}
      >
        <span className="relative inline-block">
          Growth.
          {/* The loop is positioned against the GROWTH word itself. Its wrapper
              edges are the visible ellipse bounds (MarkerCircle's viewBox is
              the path's measured bbox): sides are a share of the word width
              with a 10px floor; top and bottom are independent offsets.
              The glyphs overshoot the line box by ~0.035em above and end at the
              baseline ~0.01em below it. On phones the approved underline sits
              only ~2px under the baseline, so the bottom stays just inside the
              box there; from sm up there is room to extend below the word. */}
          <span
            data-hero-loop=""
            className="pointer-events-none absolute -inset-x-[max(15%,10px)] -top-[0.18em] bottom-[0.03em] sm:-inset-x-[max(15%,100px)] sm:-bottom-[0.22em]"
            aria-hidden="true"
          >
            {growthSettled ? <MarkerCircle color="#ffffff" className="opacity-90" drawOnMount /> : null}
          </span>
          {/* Underline sits well below the word, clear of the loop. */}
          <span className="absolute -bottom-[0.16em] left-1/2 h-[clamp(10px,0.05em,18px)] w-[102%] -translate-x-1/2 [&>svg]:h-full [&>svg]:w-full">
            <MarkerUnderline />
          </span>
        </span>
      </span>
    </h1>
  );
}

export function LandingPage() {
  const [menuOpen, setMenuOpen] = useState(false);
  const reducedMotion = useReducedMotion();
  const [intro, setIntro] = useState<"logo" | "fade" | "done">(() => {
    if (typeof window === "undefined") return "done";
    if (introShownInThisPageLoad) return "done";
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return "done";
    return "logo";
  });

  useEffect(() => {
    if (intro !== "logo") return;
    // Set immediately so an internal route change never replays it.
    introShownInThisPageLoad = true;
    const timer = window.setTimeout(() => setIntro("fade"), 2000);
    return () => window.clearTimeout(timer);
  }, [intro]);

  useEffect(() => {
    if (intro !== "fade") return;
    const timer = window.setTimeout(() => setIntro("done"), 550);
    return () => window.clearTimeout(timer);
  }, [intro]);

  // The headline starts as the splash begins to fade, so the two motions meet.
  const revealed = intro !== "logo";

  return (
    <div className="min-h-dvh bg-bg text-fg">
      {intro !== "done" ? <IntroSplash fading={intro === "fade"} /> : null}
      {/* No-JS fallback: reveal wrappers stay visible without the observer. */}
      <noscript>
        <style>{".gs-reveal{opacity:1 !important;transform:none !important}"}</style>
      </noscript>

      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:bg-bg-raised focus:px-4 focus:py-2 focus:text-fg"
      >
        Skip to content
      </a>

      <header className="sticky top-0 z-40 border-b border-line bg-bg">
        <div className="flex h-16 items-center gap-4 px-5 sm:px-8 lg:px-[2.34375rem]">
          <Link href="/" aria-label="GrowthOS home" className="min-w-0">
            {/* The asset is 1536×1024 with the illustration in only the middle
                ~35%×44%; h-12 plus the negative side margins sizes and seats the
                visible mark, not its transparent padding. */}
            <Wordmark priority markClassName="h-12 -mx-[23px]" />
          </Link>

          <nav aria-label="Landing" className="ml-6 hidden items-center gap-1 lg:flex">
            {NAV_LINKS.map((link) => (
              <a
                key={link.href}
                href={link.href}
                className="px-3 py-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-fg-muted transition-colors hover:text-fg"
              >
                {link.label}
              </a>
            ))}
          </nav>

          <div className="ml-auto flex items-center gap-2">
            <Link href="/login" className={buttonClasses({ variant: "ghost", size: "sm" })}>
              Log in
            </Link>
            <Link href="/register" className={buttonClasses({ variant: "primary", size: "sm" })}>
              Get started
            </Link>
            <button
              type="button"
              aria-label={menuOpen ? "Close menu" : "Open menu"}
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((open) => !open)}
              className="flex h-9 w-9 items-center justify-center text-fg transition-colors hover:bg-bg-raised lg:hidden"
            >
              {menuOpen ? <X className="h-4.5 w-4.5" /> : <Menu className="h-4.5 w-4.5" />}
            </button>
          </div>
        </div>

        {menuOpen ? (
          <nav aria-label="Landing mobile" className="border-t border-line px-5 py-3 lg:hidden">
            {NAV_LINKS.map((link) => (
              <a
                key={link.href}
                href={link.href}
                onClick={() => setMenuOpen(false)}
                className="flex min-h-11 items-center text-[12px] font-semibold uppercase tracking-[0.16em] text-fg-muted"
              >
                {link.label}
              </a>
            ))}
          </nav>
        ) : null}
      </header>

      <main id="main">
        {/* ---------------------------------------------------------------- */}
        {/* 01 / Hero                                                        */}
        {/* ---------------------------------------------------------------- */}
        <section className="relative isolate flex min-h-[calc(100svh-4rem)] items-center justify-center overflow-hidden bg-ink">
          {/* The supplied film plays as a full-bleed background, cover-cropped
              (never stretched), muted and inline. Its source file is untouched. */}
          <video
            className="absolute inset-0 h-full w-full object-cover"
            src="/media/growthos-hero.mp4"
            poster="/media/growthos-hero-poster.jpg"
            autoPlay={!reducedMotion}
            muted
            loop
            playsInline
            preload="metadata"
            aria-hidden="true"
            tabIndex={-1}
          />
          {/* One flat translucent layer keeps the film visible under the type. */}
          <div aria-hidden="true" className="absolute inset-0 bg-ink/65" />

          <div className="relative w-full px-5 py-16 sm:px-8 lg:px-[2.34375rem]">
            <RollingHeadline revealed={revealed} />
          </div>
        </section>

        {/* ---------------------------------------------------------------- */}
        {/* 02 / The loop                                                    */}
        {/* ---------------------------------------------------------------- */}
        <section id="loop" className="scroll-mt-16 px-3 pt-[1.875rem] sm:px-6">
          <div className="bg-khaki px-5 pb-16 pt-12 text-ink sm:px-10 sm:pb-20 sm:pt-16 lg:px-[2.34375rem]">
            <Reveal>
              <p className="meta text-ink/60">02 / The loop</p>
              <h2 className="mt-5 max-w-[16ch] font-display text-[clamp(2.1rem,5.2vw,4.4rem)] leading-[0.9]">
                Eight steps, one system
              </h2>
            </Reveal>

            <ol className="mt-10 border-t border-ink/20">
              {WORKFLOW.map((item, index) => (
                <li key={item.step}>
                  <Reveal delay={index < 4 ? index * 40 : 0}>
                    <div className="grid grid-cols-[2.6rem_1fr] gap-x-3 border-b border-ink/20 py-5 sm:grid-cols-[4.5rem_14rem_1fr] sm:items-baseline sm:gap-x-8">
                      <span className="pt-0.5 font-display text-[13px] uppercase tracking-[0.08em] text-ink/55 sm:pt-0">{item.step}</span>
                      <h3 className="font-display text-[clamp(1.25rem,2.4vw,1.75rem)] uppercase leading-none">
                        {item.name}
                      </h3>
                      <p className="col-start-2 mt-1.5 text-[13.5px] leading-relaxed text-ink/75 sm:col-span-1 sm:mt-0">
                        {item.copy}
                      </p>
                    </div>
                  </Reveal>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* ---------------------------------------------------------------- */}
        {/* 03 / Capabilities                                                */}
        {/* ---------------------------------------------------------------- */}
        <section id="capabilities" className="scroll-mt-16 px-3 sm:px-6">
          <div className="bg-bg pb-16 pt-16 sm:pb-20 sm:pt-20">
            <Reveal>
              <div className="flex flex-wrap items-end justify-between gap-4 px-2 pb-10 sm:px-4">
                <div>
                  <p className="meta">03 / Capabilities</p>
                  <h2 className="mt-3 max-w-[16ch] font-display text-[clamp(1.9rem,4.6vw,3.6rem)] leading-[0.92] text-fg">
                    What is in the box
                  </h2>
                </div>
                <p className="max-w-[40ch] text-[13px] leading-relaxed text-fg-muted">
                  The modules that exist in GrowthOS today, and the practical job each one does.
                </p>
              </div>
            </Reveal>

            <div className="grid border-t border-line sm:grid-cols-2">
              {CAPABILITIES.map((capability, index) => (
                <Reveal key={capability.name} delay={index < 4 ? index * 50 : 0}>
                  <div className="group flex h-full flex-col gap-2 border-b border-line px-2 py-6 transition-colors hover:bg-bg-raised sm:px-4">
                    <div className="flex items-baseline justify-between gap-3">
                      <h3 className="text-[14px] font-semibold uppercase tracking-[0.1em] text-fg">
                        {capability.name}
                      </h3>
                      <ArrowRight
                        className="h-3.5 w-3.5 shrink-0 text-fg-subtle transition-transform duration-200 group-hover:translate-x-1 group-hover:text-accent-text"
                        aria-hidden="true"
                      />
                    </div>
                    <p className="text-[13.5px] leading-relaxed text-fg-muted">{capability.copy}</p>
                  </div>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        {/* ---------------------------------------------------------------- */}
        {/* 04 / Begin                                                       */}
        {/* ---------------------------------------------------------------- */}
        <section id="begin" className="scroll-mt-16 px-3 sm:px-6">
          <div className="bg-hero-red px-5 pb-14 pt-12 text-cream sm:px-10 sm:pb-16 sm:pt-16 lg:px-[2.34375rem]">
            <Reveal>
              <p className="meta meta-on-red">04 / Begin</p>
              <h2 className="mt-5 font-display text-[clamp(2.6rem,8vw,7rem)] leading-[0.86] text-cream">
                Start
                <br />
                the loop.
              </h2>
            </Reveal>
            <Reveal delay={80}>
              <div className="mt-8 flex flex-wrap items-center gap-3">
                <Link
                  href="/register"
                  className="inline-flex h-12 cursor-pointer items-center justify-center gap-2 rounded-[0.6rem] bg-cream px-6 text-[12.5px] font-semibold uppercase tracking-[0.08em] text-ink transition-colors hover:bg-bone"
                >
                  Enter GrowthOS
                  <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                </Link>
                <Link
                  href="/login"
                  className="inline-flex h-12 cursor-pointer items-center justify-center gap-2 rounded-[0.6rem] border border-cream/40 px-6 text-[12.5px] font-semibold uppercase tracking-[0.08em] text-cream transition-colors hover:border-cream hover:bg-cream/10"
                >
                  Sign in
                </Link>
              </div>
              <p className="mt-6 max-w-[52ch] text-[13px] leading-relaxed text-cream/80">
                Runs on the free tier of Vercel, Render and Supabase. Your workspace is private by default, and
                nothing leaves it without your action.
              </p>
            </Reveal>
          </div>
        </section>
      </main>

      {/* ------------------------------------------------------------------ */}
      {/* Footer                                                             */}
      {/* ------------------------------------------------------------------ */}
      <footer className="px-5 py-10 sm:px-8 lg:px-[2.34375rem]">
        <div className="flex flex-col gap-8 border-t border-line pt-8 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex flex-col gap-3">
            <Wordmark />
            <p className="meta">Evidence-led growth operations</p>
          </div>
          <nav aria-label="Footer" className="grid grid-cols-2 gap-x-12 gap-y-2 sm:grid-cols-1">
            {NAV_LINKS.map((link) => (
              <a
                key={link.href}
                href={link.href}
                className="text-[11px] font-semibold uppercase tracking-[0.16em] text-fg-muted transition-colors hover:text-fg"
              >
                {link.label}
              </a>
            ))}
            <Link
              href="/login"
              className="text-[11px] font-semibold uppercase tracking-[0.16em] text-fg-muted transition-colors hover:text-fg"
            >
              Sign in
            </Link>
            <Link
              href="/register"
              className="text-[11px] font-semibold uppercase tracking-[0.16em] text-accent-text transition-colors hover:text-fg"
            >
              Create account
            </Link>
          </nav>
        </div>
        <div className="mt-8 flex flex-wrap items-center justify-between gap-2">
          <p className="text-[10.5px] uppercase tracking-[0.16em] text-fg-subtle">GrowthOS · Digital-first businesses</p>
          <p className="text-[10.5px] uppercase tracking-[0.16em] text-fg-subtle">
            Research → Diagnose → Prioritise → Experiment → Execute → Measure → Learn
          </p>
        </div>
      </footer>
    </div>
  );
}
