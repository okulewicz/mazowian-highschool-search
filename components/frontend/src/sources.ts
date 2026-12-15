export function scheduleSummary(sources: Record<string, unknown>[], date: string): string {
  const feeds = sources.filter((source) => source.kind === "static-gtfs");
  if (!feeds.length) return "Brak danych rozkładów komunikacji publicznej.";

  const names = feeds.map((feed) => typeof feed.id === "string" ? feed.id : "nieznane źródło");
  const details = feeds.map((feed, index) => {
    const from = typeof feed.service_valid_from === "string" ? feed.service_valid_from : null;
    const to = typeof feed.service_valid_to === "string" ? feed.service_valid_to : null;
    if (!to) return `${names[index]}: brak informacji o ważności`;
    const outside = date && ((from && date < from) || date > to);
    return `${names[index]}: do ${to}${outside ? " (poza zakresem wybranej daty)" : ""}`;
  });
  return `Dostępne rozkłady: ${names.join(", ")}. Wyszukiwanie obejmuje tylko te źródła, nie całą komunikację. ${details.join("; ")}.`;
}

function validDate(value: unknown): value is string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}

export function oldestTuesdayForWtp(sources: Record<string, unknown>[]): string | null {
  const feed = sources.find((source) => source.kind === "static-gtfs" && source.id === "warsaw");
  if (!feed || !validDate(feed.service_valid_from) || !validDate(feed.service_valid_to) ||
      feed.service_valid_from > feed.service_valid_to) return null;

  const start = new Date(`${feed.service_valid_from}T00:00:00Z`);
  const daysUntilTuesday = (2 - start.getUTCDay() + 7) % 7;
  const tuesday = new Date(start.getTime() + daysUntilTuesday * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
  return tuesday <= feed.service_valid_to ? tuesday : null;
}
