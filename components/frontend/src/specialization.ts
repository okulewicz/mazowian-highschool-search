// School profile from last round's thresholds: which classes (directions) a school is
// sought after for, or whether its thresholds are level. Pure model; context, not a prediction.
import { OTHER_DIRECTION, type TagConfig } from "./profile-tags.ts";
import type { ClassView } from "./school-classes.ts";

// Below this spread (points, 200-point scale) thresholds count as level.
export const LEVEL_SPREAD = 15;
// A direction is a specialisation when its classes average at least this much above the rest.
export const FOCUS_GAP = 10;

export type Specialization = {
  kind: "level" | "focused" | "spread";
  lo: number; hi: number; median: number;
  // Direction that stands out (focused) and the classes above the school median by FOCUS_GAP or more.
  direction: string | null; standout: string[];
  text: string;
};

const pl = (value: number) => String(Math.round(value * 10) / 10).replace(".", ",");
const mean = (values: number[]) => values.reduce((sum, value) => sum + value, 0) / values.length;

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

export function schoolSpecialization(classes: ClassView[], config: TagConfig): Specialization | null {
  const scored = classes.filter((item) => item.threshold.min !== null);
  if (scored.length < 2) return null;
  const mins = scored.map((item) => item.threshold.min!);
  const lo = Math.min(...mins), hi = Math.max(...mins), mid = median(mins);
  const standout = scored.filter((item) => item.threshold.min! - mid >= FOCUS_GAP).map((item) => item.id);
  if (hi - lo < LEVEL_SPREAD) {
    return { kind: "level", lo, hi, median: mid, direction: null, standout: [],
      text: `Progi wyrównane (${pl(lo)}-${pl(hi)} pkt): żadna klasa wyraźnie nie odstaje.` };
  }
  let best: { id: string; gap: number; inside: number; outside: number } | null = null;
  for (const id of config.tags.filter((tag) => tag !== OTHER_DIRECTION)) {
    const inside = scored.filter((item) => item.tags.includes(id)).map((item) => item.threshold.min!);
    const outside = scored.filter((item) => !item.tags.includes(id)).map((item) => item.threshold.min!);
    if (!inside.length || !outside.length) continue;
    const gap = mean(inside) - mean(outside);
    if (gap >= FOCUS_GAP && (!best || gap > best.gap)) best = { id, gap, inside: mean(inside), outside: mean(outside) };
  }
  if (best) {
    return { kind: "focused", lo, hi, median: mid, direction: best.id, standout,
      text: `Specjalność: ${config.labels[best.id] ?? best.id} - średnio ${pl(best.inside)} pkt wobec ${pl(best.outside)} pkt w pozostałych klasach.` };
  }
  const top = scored.reduce((a, b) => (b.threshold.min! > a.threshold.min! ? b : a));
  return { kind: "spread", lo, hi, median: mid, direction: null, standout,
    text: `Duży rozrzut progów (${pl(lo)}-${pl(hi)} pkt); najwyżej: ${top.code ?? top.label} (${pl(top.threshold.min!)} pkt).` };
}
