# GrowthOS design system

The product is a **warm editorial operations workspace**: ink navigation and paper surfaces, hairline rules, compact typography, mono metadata and a single terracotta signal accent. It is deliberately not a generic dashboard of floating cards. The interface should read like one connected operating document for a growth team.

## Principles

1. **One workflow, not unrelated cards.** Research → diagnosis → opportunities → experiments → execution → measurement is the backbone of the navigation, the overview and the detail screens.
2. **Hierarchy comes from type and space.** Page titles use the serif display face; section labels use mono eyebrows; body copy stays compact. Borders and shadows are quiet.
3. **One accent, used for signal.** Terracotta marks primary actions, selection and attention. Green, amber and red are reserved for state, never decoration.
4. **Real data only.** Empty, loading, error and inactive states are explicit. No fabricated metrics, sample production rows or invented AI conclusions.
5. **Quiet motion.** A single short rise animation and colour transitions; all animation collapses under `prefers-reduced-motion`.
6. **Dense but calm tables.** Hairline row rules, mono numeric columns, horizontal scroll contained inside the table wrapper.

## Foundations

### Typography

| Role | Family | Usage |
| --- | --- | --- |
| Display | Iowan Old Style / Palatino / Georgia system stack (`--font-serif`) | Page titles and hero numbers only |
| UI / body | Geist Sans (`--font-geist-sans`) | Navigation, body copy, forms, tables |
| Metadata | Geist Mono (`--font-geist-mono`) | Eyebrows, counts, timestamps, status, breadcrumbs |

Utilities in `app/globals.css`:

- `.font-display` — serif display face, weight 400, tight tracking.
- `.eyebrow` — 11px mono, uppercase, `0.14em` tracking, subtle ink.
- `.meta` — 11px mono for secondary metadata.
- `.prose-measure` — 68ch reading measure.

### Colour tokens

Defined in `:root` and mapped through `@theme inline`, with a dark palette under `prefers-color-scheme: dark`.

| Token | Light | Purpose |
| --- | --- | --- |
| `--bg` | `#f6f2ea` | Page paper |
| `--bg-raised` | `#fffdf8` | Cards, dialogs, raised inputs |
| `--bg-muted` | `#efe9dd` | Quiet fills and hover |
| `--bg-ink` | `#17140f` | Sidebar and ink panels |
| `--fg` | `#1c1914` | Primary text |
| `--fg-muted` | `#6b6457` | Secondary text |
| `--fg-subtle` | `#938b7b` | Metadata and placeholders |
| `--line` | `#e4ddcf` | Hairline rules and borders |
| `--line-strong` | `#d2c8b5` | Input borders and stronger separation |
| `--accent` | `#b4512c` | Primary action and attention |
| `--accent-soft` | `#f4e3d8` | Selected and tinted surfaces |
| `--success` | `#3d7350` | Completed / healthy state |
| `--warning` | `#98680f` | Pending / caution state |
| `--destructive` | `#a63a2c` | Failed / destructive state |
| `--focus` | `#b4512c` | `:focus-visible` outline |

### Layout and responsive rules

- 4px spacing base; page content uses `px-4 sm:px-6 lg:px-8` and a `max-w-[84rem]` canvas.
- Sidebar is visible from `md` (768px), collapsible on desktop and stored in `growthos:sidebar`. Below `md` it becomes a `Navigation` dialog on `Open menu`.
- Header keeps the company switcher and sign-out on mobile; feedback and settings move into the navigation drawer below `sm` to avoid overflow at 375px.
- Data tables scroll inside `.thin-scroll` wrappers; the document itself must never scroll horizontally.
- Grids collapse from three or four columns to two and then one; dialogs cap at `calc(100%-2rem)` width and scroll internally.

### Surfaces, rules and focus

- `.paper` — raised surface, 1px hairline border, `0.5rem` radius, near-invisible top highlight.
- `.rule` — 1px divider for editorial sections.
- `.thin-scroll` — warm, thin scrollbars on dense panels.
- `.animate-rise` — 6px fade/rise, disabled under reduced motion.
- Every interactive element uses the shared `:focus-visible` outline and the same colour transition.

## Components

| Component | File | Notes |
| --- | --- | --- |
| Button | `components/ui/button.tsx` | Variants `primary`, `secondary`, `ghost`, `destructive`, `ink`; sizes `sm`, `md`, `lg`; squared `rounded-md`. |
| Badge | `components/ui/badge.tsx` | Mono, squared; `default`, `blue`, `green`, `amber`, `red` map to semantic state. |
| Card | `components/ui/card.tsx` | Hairline paper surface; no heavy shadow. |
| Input / Textarea | `components/ui/input.tsx`, `textarea.tsx` | Label, hint and error slots; consistent height and border. |
| Select | `components/ui/select.tsx` | Native select with shared styling and optional `aria-label`. |
| Table | `components/ui/table.tsx` | Header rules, compact cells, wrapper owns horizontal scroll. |
| Dialog | `components/ui/dialog.tsx` | Paper panel, mono eyebrow, internal scroll, capped mobile width. |
| Empty state | `components/ui/empty-state.tsx` | Explicit title, explanation and optional action. |
| Skeleton | `components/ui/skeleton.tsx` | Muted pulse used only while data is genuinely loading. |
| Toast | `components/ui/toast.tsx` | Bottom-corner confirmation for real mutations. |
| Page header | `components/layout/page-header.tsx` | Mono breadcrumb/eyebrow, serif title, description and actions. |
| App shell | `components/layout/app-shell.tsx` | Ink grouped sidebar, collapse, mobile drawer, company switcher, account actions. |
| Research panel | `components/shared/research-panel.tsx` | Research run state, pages and evidence with honest polling states. |
| Evidence viewer | `components/shared/evidence-viewer.tsx` | Read-only evidence rows used across diagnosis and opportunity detail. |

## Navigation model

- **Workspace** — Overview, Companies
- **Growth loop** — Business Intelligence, Growth Diagnosis, Opportunities, Experiments, Execution, Analytics
- **Configure** — Integrations, Settings, and Admin for allowlisted product owners

The company switcher is always visible in the header. The overview derives its next action only from persisted company data.

## Screen coverage

The redesign covers authentication (`/login`, `/register`), onboarding (`/companies/onboarding`), overview (`/`), companies (`/companies`, `/companies/[companyId]`), business intelligence (`/bi`), diagnosis (`/diagnosis`), opportunities (`/opportunities`), experiments (`/experiments`, `/experiments/[experimentId]`), execution (`/execution`), analytics (`/analytics`), integrations (`/integrations`), settings (`/settings`) and admin (`/admin`).

## Verification

- `npm run typecheck` — passed.
- `npx eslint app components lib hooks types` — 0 errors, 9 known React Compiler / `exhaustive-deps` warnings.
- `npm run build` — 19 routes.
- Backend `pytest` — 129 passed.
- `npm run e2e` — 40 passed against isolated `backend/e2e.db` on ports 8301/3101.
- Layout audit across 13 routes × desktop (1440px), tablet (768px) and mobile (375px): no document overflow, uncontained tables or clipped text.

The before/after capture set (45 images per state, plus `index.html` side-by-side gallery) lives in `frontend/visual-review/` and is intentionally gitignored. Playwright clears `frontend/test-results/` on every run, so visual artifacts are kept outside it.
