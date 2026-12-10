# GrowthOS design system

GrowthOS is a **soot-black editorial operations workspace**: a dark canvas, cream reading type, one hero-red signal, Anton for display voice and Archivo for interface text. It is deliberately not a generic dashboard of floating cards. The product should read as one connected operating document across all six stages.

## Principles

1. **One workflow, not unrelated cards.** Research → diagnose → strategies/experiments → workflow audit → execution → analytics is the backbone of the navigation, overview and detail screens.
2. **Hierarchy comes from type and space.** Display headlines are large and tightly leaded; section labels are uppercase eyebrows; body copy stays compact. Depth comes from stacked surfaces and hairline rules, not shadows.
3. **One accent, used for signal.** Hero red marks primary actions, selection and attention. Green, amber and red are reserved for state.
4. **Real data only.** Empty, loading, error and partial states are explicit. No fabricated metrics, sample production rows or invented AI conclusions.
5. **Quiet motion.** Short rises, colour transitions and one drawer/sheet vocabulary; everything collapses under `prefers-reduced-motion`.
6. **Dense but calm tables.** Hairline row rules, tabular numerals, and horizontal scrolling contained inside the table wrapper.

## Foundations

### Typography

| Role | Family | Usage |
| --- | --- | --- |
| Display | Anton (`--font-anton`) | Page titles, section headlines, hero numbers |
| UI / body | Archivo (`--font-archivo`) | Navigation, body copy, forms, tables |
| Metadata | Archivo, uppercase + tracking | Eyebrows, counts, timestamps, status, breadcrumbs |

Utilities in `app/globals.css`:

- `.font-display` — Anton, uppercase, tight leading, never bolded.
- `.display-xl`, `.display-lg`, `.display-md`, `.display-sm` — fluid display sizes.
- `.eyebrow` — small uppercase label with wide tracking.
- `.meta` — compact uppercase metadata with tabular numerals.
- `.data` — tabular numerals for figures.
- `.prose-measure` — 68ch reading measure.

Headings use balanced wrapping; prose uses pretty wrapping.

### Colour tokens

Defined in `:root` and mapped through `@theme inline`.

| Token | Value | Purpose |
| --- | --- | --- |
| `--bg` | `#121212` (soot) | Page canvas |
| `--bg-deep` | `#0c0c0c` | Sidebar, deepest surfaces |
| `--bg-raised` | `#1f1f1f` (press) | Cards, dialogs, raised panels |
| `--bg-panel` | `#1a1917` | Secondary panels and toasts |
| `--bg-muted` | `#191817` | Quiet fills and hover |
| `--bg-sheet` | `#f4f3e3` (cream) | Editorial cream sheets |
| `--fg` | `#f4f3e3` | Primary text |
| `--fg-muted` | `#b0afa4` | Secondary text |
| `--fg-subtle` | `#8d887c` | Metadata and placeholders |
| `--line` | `#2d2a25` | Hairline rules and borders |
| `--line-strong` | `#46413a` | Input borders and stronger separation |
| `--accent` | `#f51c20` (hero red) | Signal accent |
| `--accent-fill` | `#d21016` | Filled buttons with accessible labels |
| `--accent-text` | `#ff6f6b` | Red text on dark surfaces |
| `--success` | `#86d3a1` | Completed / healthy |
| `--warning` | `#ecbd62` | Pending / caution |
| `--destructive` | `#ff7a72` | Failed / destructive |

### Brand

- One asset: `frontend/public/brand/growthos-mark.png` (cream G + red arrow).
- The wordmark is **GrowthOS in cream**; the “OS” is not a separate red brand.
- The mark is sized with its intrinsic 3:2 ratio and `object-contain`; negative margins trim only the asset's transparent padding.

### Layout and responsive rules

- Content canvas: `max-w-[1560px]`, `px-4 sm:px-6 lg:px-10`.
- Sidebar is visible from `lg` (1024px), collapsible on desktop and stored in `growthos:sidebar`. Below `lg` it becomes a `Navigation` drawer on “Open menu”.
- Header keeps the company switcher and account actions; the mobile header stays compact at 375px.
- Data tables scroll inside `.scroll-x` / `.thin-scroll`; the document itself must never scroll horizontally.
- Dialogs are bottom sheets on mobile and centred panels from `sm`; content scrolls internally.

### Surfaces, rules and focus

- `.sheet` / `.sheet-dark` — full-bleed editorial sheets with rounded top corners.
- `.paper` / `.surface` — raised panel, hairline border, card radius.
- `.surface-quiet` / `.surface-inset` — quieter and inset fills.
- `.rule` / `.rule-ink` — editorial dividers.
- `.thin-scroll` / `.scroll-x` — contained scrolling.
- Every interactive element uses the shared `:focus-visible` outline and the same colour transition.

### Motion

Tokens live in `:root` (`--motion-fast/base/slow/sheet/drawer/reveal/intro/hero`, one easing curve and a 6px distance). Components consume recipes from `lib/motion.ts`; all animation is disabled or shortened under reduced motion.

## Components

| Component | File | Notes |
| --- | --- | --- |
| Button | `components/ui/button.tsx` | Variants `primary`, `secondary`, `ghost`, `destructive`, `ink`; sizes `sm`, `md`, `lg`; shared `buttonClasses` for links. |
| Badge | `components/ui/badge.tsx` | Uppercase, hairline, semantic colours. |
| Card | `components/ui/card.tsx` | Raised border-only surface; `SectionHeading` keeps module rhythm. |
| Input / Textarea / Select | `components/ui/*` | Shared height, radius, focus and error state; labels are associated even without an explicit id. |
| Table | `components/ui/table.tsx` | Sticky-style header rule, compact cells; wrapper owns horizontal scroll. |
| Dialog | `components/ui/dialog.tsx` | Mobile bottom sheet, centred desktop panel, internal scroll, focus trap. |
| Empty state | `components/ui/empty-state.tsx` | Explicit title, explanation, framed icon and optional action. |
| Skeleton | `components/ui/skeleton.tsx` | Muted pulse only while data is genuinely loading. |
| Toast | `components/ui/toast.tsx` | Top-corner confirmation for real mutations. |
| Page header | `components/layout/page-header.tsx` | Eyebrow with signal rule, display title, description and actions. |
| App shell | `components/layout/app-shell.tsx` | Grouped sidebar, collapse, mobile drawer, company switcher, account actions. |
| Research panel | `components/shared/research-panel.tsx` | Research run state, pages and evidence with honest polling states. |
| Evidence viewer | `components/shared/evidence-viewer.tsx` | Read-only evidence rows used across diagnosis and opportunity detail. |
| Metric chart | `components/analytics/metric-chart.tsx` | Dependency-free SVG trend from persisted observations. |

## Navigation model

- **Workspace** — Overview, Companies
- **Growth loop** — Business Intelligence, Growth Diagnosis, Opportunities, Experiments, Workflow Audit, Execution, Analytics
- **Configure** — Integrations, Settings, and Admin for allowlisted product owners

The company switcher is always available. The overview derives its next action only from persisted company data.

## Screen coverage

Authentication (`/login`, `/register`), onboarding (`/companies/onboarding`), overview (`/`), companies (`/companies`, `/companies/[companyId]`), business intelligence (`/bi`), diagnosis (`/diagnosis`), opportunities (`/opportunities`), experiments (`/experiments`, `/experiments/[experimentId]`), workflow audit (`/workflow-audit`), execution (`/execution`), analytics (`/analytics`), integrations (`/integrations`), settings (`/settings`) and admin (`/admin`).

## Verification

- `npm run typecheck` — passed.
- `npx eslint app components lib hooks types` — 0 errors, 9 known React Compiler / `exhaustive-deps` warnings.
- `npm run build` — passed.
- `npm run e2e` — 71 passed against the isolated `backend/e2e.db` on ports 8301/3101.
- Backend SQLite and PostgreSQL integration suites pass; see `docs/PRODUCT_IMPLEMENTATION_STATUS.md` for current counts.

Visual artifacts are intentionally kept outside `frontend/test-results/`, which Playwright clears on every run.
