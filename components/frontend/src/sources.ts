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
