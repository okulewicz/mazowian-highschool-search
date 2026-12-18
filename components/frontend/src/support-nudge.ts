export const SUPPORT_NUDGE_DELAY_MS = 100_000;
const NUDGE_DURATION_MS = 2_500;
const HIDE_AFTER_SCROLL_PX = 120;

/**
 * Support banner behaviour: on desktop one brief highlight after 100 s
 * (skipped once the link was clicked); on mobile the sticky bar slides away
 * while scrolling down and returns when scrolling up.
 */
export function setupSupportNudge(): void {
  const banner = document.querySelector<HTMLElement>(".support-banner");
  const link = banner?.querySelector<HTMLElement>("a");
  if (!banner || !link) return;
  const desktop = window.matchMedia("(min-width: 761px)");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  let clicked = false;
  link.addEventListener("click", () => { clicked = true; });

  window.setTimeout(() => {
    if (clicked || !desktop.matches || reduced.matches || document.hidden) return;
    link.classList.add("nudge");
    window.setTimeout(() => link.classList.remove("nudge"), NUDGE_DURATION_MS);
  }, SUPPORT_NUDGE_DELAY_MS);

  let lastY = window.scrollY;
  window.addEventListener("scroll", () => {
    const y = window.scrollY;
    if (!desktop.matches) {
      banner.classList.toggle("support-hidden", y > lastY && y > HIDE_AFTER_SCROLL_PX);
    }
    lastY = y;
  }, { passive: true });
}
