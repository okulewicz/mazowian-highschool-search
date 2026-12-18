export const SUPPORT_NUDGE_DELAY_MS = 100_000;
const NUDGE_DURATION_MS = 2_500;
const HIDE_AFTER_SCROLL_PX = 120;
const CLICKED_KEY = "support-link-clicked";

function supportClicked(): boolean {
  try { return localStorage.getItem(CLICKED_KEY) === "1"; } catch { return false; }
}

/** An arrow spirals in from the right towards the link, leaving fading sparkles. */
function flyArrow(link: HTMLElement): void {
  const DURATION = 1600;
  const FROM = 260;
  const AMPLITUDE = 38;
  const TURNS = 2.5;
  const point = (t: number) => ({
    x: (1 - t) * FROM,
    y: Math.sin(t * TURNS * 2 * Math.PI) * (1 - t) * AMPLITUDE,
  });
  const arrow = document.createElement("span");
  arrow.className = "nudge-arrow";
  arrow.setAttribute("aria-hidden", "true");
  arrow.textContent = "➤";
  const frames: Keyframe[] = [];
  for (let i = 0; i <= 40; i++) {
    const t = i / 40;
    const p = point(t);
    const q = point(Math.min(1, t + 0.01));
    const angle = (Math.atan2(q.y - p.y, q.x - p.x) * 180) / Math.PI + 180;
    frames.push({
      transform: `translate(${p.x}px, ${p.y}px) rotate(${angle}deg) scale(${1 - t * 0.4})`,
      opacity: t < 0.1 ? t * 10 : t > 0.9 ? (1 - t) * 10 : 1,
      offset: t,
    });
  }
  link.append(arrow);
  arrow.animate(frames, { duration: DURATION, easing: "ease-in-out" }).finished
    .finally(() => arrow.remove());

  for (let i = 1; i <= 7; i++) {
    const t = i / 9;
    const p = point(t);
    const dust = document.createElement("span");
    dust.className = "nudge-dust";
    dust.setAttribute("aria-hidden", "true");
    dust.textContent = "✦";
    dust.style.transform = `translate(${p.x}px, ${p.y}px)`;
    link.append(dust);
    dust.animate(
      [{ opacity: 0, scale: "0.4" }, { opacity: 1, scale: "1" }, { opacity: 0, scale: "0.2" }],
      { duration: 700, delay: t * DURATION, easing: "ease-out", fill: "backwards" },
    ).finished.finally(() => dust.remove());
  }
}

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
  let clicked = supportClicked();
  link.addEventListener("click", () => {
    clicked = true;
    try { localStorage.setItem(CLICKED_KEY, "1"); } catch { /* storage unavailable */ }
  });

  window.setTimeout(() => {
    if (clicked || !desktop.matches || reduced.matches || document.hidden) return;
    link.classList.add("nudge");
    window.setTimeout(() => link.classList.remove("nudge"), NUDGE_DURATION_MS);
    flyArrow(link);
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
