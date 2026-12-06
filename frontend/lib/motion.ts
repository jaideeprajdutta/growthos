/**
 * Motion recipes.
 *
 * The visual values (durations, easing, distances) live once in
 * `app/globals.css` as `--motion-*` custom properties. Components reference
 * these semantic names instead of hardcoding animation classes, so the whole
 * product moves with one vocabulary.
 *
 * Three speeds, one curve:
 * - fast:  state feedback (hover, press, focus, small fades)
 * - base:  entrances (pages, dialogs, toasts, popovers)
 * - slow:  larger surfaces (sheets, editorial reveals)
 *
 * Everything collapses under `prefers-reduced-motion` in globals.css.
 */
export const motion = {
  /** Subtle fade + short vertical drift for a route's content. */
  page: "gs-page-enter",
  /** Dialog / popover panel entrance. */
  panel: "gs-panel-enter",
  /** Dialog / popover panel exit (kept mounted briefly). */
  panelExit: "gs-panel-exit",
  /** Modal scrim entrance. */
  backdrop: "gs-backdrop-enter",
  /** Modal scrim exit. */
  backdropExit: "gs-backdrop-exit",
  /** Toast entrance from the top edge. */
  toast: "gs-toast-enter",
  /** Plain fade for content that appears in place. */
  fade: "gs-fade-enter",
  /** Brand mark breathing while a screen is loading. */
  breathe: "gs-brand-breathe",
  /** Colour-only transition for links and nav items. */
  colors: "motion-colors",
  /** Button-style feedback: colour plus a 1px press. */
  control: "motion-control",
  /** Restrained hover lift for interactive cards. */
  lift: "motion-lift",
  /** Mobile drawer entrance. */
  drawer: "animate-drawer",
  /** Mobile drawer exit. */
  drawerExit: "animate-drawer-out",
} as const;

/** Exit animation length in ms, matching `--motion-fast` in globals.css. */
export const MOTION_EXIT_MS = 150;
