"use client";

import { useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { ArrowRight, ArrowUpRight, Menu, X } from "lucide-react";
import { AnimatedBackdrop } from "@/components/landing/animated-backdrop";
import { Reveal } from "@/components/landing/reveal";
import { buttonClasses } from "@/components/ui/button";
import { MarkerUnderline } from "@/components/ui/marker";
import { Wordmark } from "@/components/shared/wordmark";
import { cn } from "@/lib/utils";

const NAV_LINKS = [
  { href: "#product", label: "Product" },
  { href: "#workflow", label: "Workflow" },
  { href: "#capabilities", label: "Capabilities" },
] as const;

const LOOP = ["Research", "Diagnose", "Prioritise", "Experiment", "Execute", "Measure", "Learn"] as const;

const WORKFLOW = [
  {
    step: "01",
    name: "Research",
    copy: "GrowthOS crawls the site you point it at, respects robots.txt, and keeps every page it scanned.",
  },
  {
    step: "02",
    name: "Evidence",
    copy: "Statements become evidence records with a source URL, an excerpt and a collection date.",
  },
  {
    step: "03",
    name: "Diagnosis",
    copy: "Findings carry a severity, a confidence score, a root-cause hypothesis and a way to validate it.",
  },
  {
    step: "04",
    name: "Opportunities",
    copy: "Each opportunity is scored deterministically from confidence and effort, so ranking is explainable.",
  },
  {
    step: "05",
    name: "Experiments",
    copy: "Turn one opportunity into a hypothesis with a baseline, a target and guardrail metrics.",
  },
  {
    step: "06",
    name: "Execution",
    copy: "Break the experiment into owned tasks. Work that needs approval waits for it.",
  },
  {
    step: "07",
    name: "Measurement",
    copy: "Record the actual numbers, entered by hand or imported from a CSV. Empty is never treated as zero.",
  },
  {
    step: "08",
    name: "Outcome review",
    copy: "Compare the result with the target and write down what was learned before moving on.",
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

const SHOWCASE = [
  {
    src: "/showcase/overview.png",
    alt: "The GrowthOS overview screen: next recommended action, running experiments and recent activity",
    label: "Overview",
    caption: "One next action, computed from what is actually recorded.",
  },
  {
    src: "/showcase/opportunities.png",
    alt: "The GrowthOS opportunities screen listing prioritised opportunities with status and scores",
    label: "Opportunities",
    caption: "Ranked by a deterministic score, each with its supporting evidence.",
  },
  {
    src: "/showcase/experiment.png",
    alt: "An experiment detail screen with hypothesis, lifecycle status and execution tasks",
    label: "Experiment",
    caption: "Hypothesis, lifecycle and tasks on a single record.",
  },
  {
    src: "/showcase/intelligence.png",
    alt: "The GrowthOS business intelligence screen with research panel and generated findings",
    label: "Intelligence",
    caption: "Company understanding built from sourced research.",
  },
] as const;

export function LandingPage() {
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <div className="min-h-dvh bg-bg text-fg">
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
            <Wordmark />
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
        {/* Hero                                                             */}
        {/* ---------------------------------------------------------------- */}
        <section className="relative overflow-hidden border-b border-line">
          <AnimatedBackdrop />
          <div className="relative flex min-h-[calc(100svh-4rem)] flex-col px-5 pb-8 pt-14 sm:px-8 sm:pt-20 lg:px-[2.34375rem]">
            <p className="gs-hero-enter eyebrow text-fg-muted" style={{ animationDelay: "60ms" }}>
              Growth operating system
            </p>

            <h1 className="gs-hero-enter mt-6 font-display text-[clamp(2.9rem,9.5vw,8.75rem)] leading-[0.85] text-fg sm:mt-8">
              <span className="block">Turn insights</span>
              <span className="block">
                into{" "}
                <span className="relative inline-block text-hero-red glow-red">
                  growth.
                  <MarkerUnderline className="absolute -bottom-2 left-0 h-3 w-full sm:-bottom-3" />
                </span>
              </span>
            </h1>

            <div className="mt-8 flex flex-col gap-6 sm:mt-10 sm:flex-row sm:items-end sm:justify-between">
              <p
                className="gs-hero-enter max-w-[46ch] text-[15px] leading-relaxed text-fg-muted sm:text-base"
                style={{ animationDelay: "160ms" }}
              >
                Research, diagnose, prioritise, experiment, execute and measure in one loop. Every decision stays
                traceable to the evidence behind it.
              </p>
              <div className="gs-hero-enter flex flex-wrap items-center gap-3" style={{ animationDelay: "240ms" }}>
                <Link href="/register" className={buttonClasses({ variant: "primary", size: "lg" })}>
                  Start with GrowthOS
                  <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                </Link>
                <Link href="/login" className={buttonClasses({ variant: "ink", size: "lg" })}>
                  Sign in
                </Link>
              </div>
            </div>

            <div className="mt-auto pt-14" aria-hidden="true">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line pt-4">
                {LOOP.map((stage, index) => (
                  <span key={stage} className="flex items-center gap-3">
                    <span className="meta">{stage}</span>
                    {index < LOOP.length - 1 ? <span className="text-fg-subtle">→</span> : null}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* ---------------------------------------------------------------- */}
        {/* Product introduction                                             */}
        {/* ---------------------------------------------------------------- */}
        <section id="product" className="scroll-mt-16 px-3 pt-[1.875rem] sm:px-6">
          <div className="sheet px-5 pb-16 pt-12 sm:px-10 sm:pb-20 sm:pt-16 lg:px-[2.34375rem]">
            <Reveal>
              <p className="meta text-fg-on-sheet-muted">01 / Why GrowthOS</p>
              <h2 className="mt-5 max-w-[18ch] font-display text-[clamp(2.1rem,5.2vw,4.4rem)] leading-[0.9] text-fg-on-sheet">
                Most tools report. GrowthOS runs the loop.
              </h2>
            </Reveal>
            <div className="mt-10 grid gap-8 sm:grid-cols-2 sm:gap-12">
              <Reveal delay={60}>
                <p className="max-w-[58ch] text-[15px] leading-relaxed text-fg-on-sheet-muted">
                  Dashboards tell you what happened. GrowthOS connects the whole operating cycle: it researches your
                  market, diagnoses bottlenecks, ranks opportunities, runs experiments and records what actually
                  changed.
                </p>
              </Reveal>
              <Reveal delay={120}>
                <p className="max-w-[58ch] text-[15px] leading-relaxed text-fg-on-sheet-muted">
                  Every finding cites the evidence it came from. You decide with the record in front of you, not a
                  confident guess, and the history stays there when the next decision comes around.
                </p>
              </Reveal>
            </div>
          </div>
        </section>

        {/* ---------------------------------------------------------------- */}
        {/* Product showcase                                                 */}
        {/* ---------------------------------------------------------------- */}
        <section className="px-3 sm:px-6">
          <div className="bg-bg pt-16 pb-4 sm:pt-20">
            <Reveal>
              <div className="flex flex-wrap items-end justify-between gap-4 px-2 pb-8 sm:px-4">
                <div>
                  <p className="meta">02 / The workspace</p>
                  <h2 className="mt-3 font-display text-[clamp(1.9rem,4.6vw,3.6rem)] leading-[0.92] text-fg">
                    The actual product
                  </h2>
                </div>
                <p className="max-w-[46ch] text-[13px] leading-relaxed text-fg-muted">
                  Real screens from the working application, not concept art. Each one is reachable after you sign in.
                </p>
              </div>
            </Reveal>

            <div className="grid gap-10 sm:gap-14">
              {SHOWCASE.map((shot, index) => (
                <Reveal key={shot.src} delay={40}>
                  <figure
                    className={cn(
                      "flex flex-col gap-4",
                      index % 2 === 1 ? "sm:pl-[8%]" : "sm:pr-[8%]"
                    )}
                  >
                    <div className="overflow-hidden border border-line-strong bg-bg-raised">
                      <div className="flex items-center gap-1.5 border-b border-line px-3 py-2.5" aria-hidden="true">
                        <span className="h-2 w-2 rounded-full bg-hero-red/70" />
                        <span className="h-2 w-2 rounded-full bg-khaki/50" />
                        <span className="h-2 w-2 rounded-full bg-cream/25" />
                        <span className="ml-3 truncate text-[10px] uppercase tracking-[0.16em] text-fg-subtle">
                          GrowthOS / {shot.label}
                        </span>
                      </div>
                      <Image
                        src={shot.src}
                        alt={shot.alt}
                        width={1440}
                        height={900}
                        sizes="(min-width: 1024px) 900px, 100vw"
                        className="h-auto w-full"
                      />
                    </div>
                    <figcaption className="flex items-baseline gap-3">
                      <span className="font-display text-[13px] uppercase tracking-[0.06em] text-fg">{shot.label}</span>
                      <span className="text-[12.5px] text-fg-muted">{shot.caption}</span>
                    </figcaption>
                  </figure>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        {/* ---------------------------------------------------------------- */}
        {/* Workflow                                                         */}
        {/* ---------------------------------------------------------------- */}
        <section id="workflow" className="scroll-mt-16 px-3 pt-[1.875rem] sm:px-6">
          <div className="bg-khaki px-5 pb-16 pt-12 text-ink sm:px-10 sm:pb-20 sm:pt-16 lg:px-[2.34375rem]">
            <Reveal>
              <p className="meta text-ink/60">03 / The loop</p>
              <h2 className="mt-5 max-w-[16ch] font-display text-[clamp(2.1rem,5.2vw,4.4rem)] leading-[0.9]">
                Eight steps, one system
              </h2>
            </Reveal>

            <ol className="mt-10 border-t border-ink/20">
              {WORKFLOW.map((item, index) => (
                <li key={item.step}>
                  <Reveal delay={index < 4 ? index * 40 : 0}>
                    <div className="grid grid-cols-[3.2rem_1fr] gap-x-4 border-b border-ink/20 py-5 sm:grid-cols-[4.5rem_14rem_1fr] sm:items-baseline sm:gap-x-8">
                      <span className="font-display text-[13px] uppercase tracking-[0.08em] text-ink/55">{item.step}</span>
                      <h3 className="font-display text-[clamp(1.25rem,2.4vw,1.75rem)] uppercase leading-none">
                        {item.name}
                      </h3>
                      <p className="col-span-2 mt-2 text-[13.5px] leading-relaxed text-ink/75 sm:col-span-1 sm:mt-0">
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
        {/* Capabilities                                                     */}
        {/* ---------------------------------------------------------------- */}
        <section id="capabilities" className="scroll-mt-16 px-3 sm:px-6">
          <div className="bg-bg pb-16 pt-16 sm:pb-20 sm:pt-20">
            <Reveal>
              <div className="flex flex-wrap items-end justify-between gap-4 px-2 pb-10 sm:px-4">
                <div>
                  <p className="meta">04 / Capabilities</p>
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
                      <h3 className="text-[13px] font-semibold uppercase tracking-[0.1em] text-fg">
                        {capability.name}
                      </h3>
                      <ArrowRight
                        className="h-3.5 w-3.5 shrink-0 text-fg-subtle transition-transform duration-200 group-hover:translate-x-1 group-hover:text-accent-text"
                        aria-hidden="true"
                      />
                    </div>
                    <p className="text-[13px] leading-relaxed text-fg-muted">{capability.copy}</p>
                  </div>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        {/* ---------------------------------------------------------------- */}
        {/* Closing                                                          */}
        {/* ---------------------------------------------------------------- */}
        <section className="px-3 sm:px-6">
          <div className="bg-hero-red px-5 pb-14 pt-12 text-cream sm:px-10 sm:pb-16 sm:pt-16 lg:px-[2.34375rem]">
            <Reveal>
              <p className="meta text-cream/70">05 / Begin</p>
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
