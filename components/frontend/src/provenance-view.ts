import { missingThresholdNotice } from "./missing-threshold";
import {
  NO_DATA, OSM_ATTRIBUTION, PROTOTYPE_NOTICE, dataLabel, distributionText, feedSources, kindText, pointsKindText, schoolSources,
  termsText,
} from "./provenance";

const row = (term: string, value: string | HTMLElement): [HTMLElement, HTMLElement] => {
  const dt = document.createElement("dt"), dd = document.createElement("dd");
  dt.textContent = term;
  dd.append(value);
  return [dt, dd];
};
const link = (url: string | null): string | HTMLElement => {
  if (!url) return NO_DATA;
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.target = "_blank";
  anchor.rel = "noopener noreferrer";
  anchor.textContent = url;
  return anchor;
};
const card = (title: string, rows: [HTMLElement, HTMLElement][]): HTMLElement => {
  const section = document.createElement("section");
  const heading = document.createElement("h4");
  heading.textContent = title;
  const dl = document.createElement("dl");
  dl.append(...rows.flat());
  section.append(heading, dl);
  return section;
};

export async function loadSchoolManifest(): Promise<unknown> {
  try {
    const response = await fetch("/data/manifest.json", { cache: "no-cache" });
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}

export function renderProvenance(schoolManifest: unknown, transportManifest: unknown) {
  const banner = document.getElementById("prototype-banner");
  if (banner) banner.textContent = PROTOTYPE_NOTICE;
  const label = dataLabel(schoolManifest);
  const dataBanner = document.getElementById("data-label");
  if (dataBanner) {
    dataBanner.textContent = label ?? "";
    dataBanner.hidden = !label;
  }
  const panel = document.getElementById("data-sources");
  document.getElementById("sources-link")?.addEventListener("click", () => {
    (document.getElementById("sources-panel") as HTMLDetailsElement | null)?.setAttribute("open", "");
  });
  if (!panel) return;
  const schools = schoolSources(schoolManifest).map((source) => card(source.title ?? source.id, [
    row("Identyfikator zbioru", source.id),
    row("Wydawca", source.publisher ?? NO_DATA),
    row("Adres źródła", link(source.url)),
    row("Data pobrania", source.retrievedAt ?? NO_DATA),
    row("Rok / edycja", source.edition ?? NO_DATA),
    row("Rodzaj źródła", kindText(source.kind)),
    row("Warunki ponownego użycia", termsText(source.terms)),
    row("Dystrybucja", distributionText(source.distribution)),
    row("Przetwarzanie", source.processing ?? NO_DATA),
    row("Rodzaj progów", source.pointsKind ? pointsKindText(source.pointsKind) : "ten zbiór nie zawiera progów"),
  ]));
  const feeds = feedSources(transportManifest).map((feed) => card(feed.id, [
    row("Rodzaj", feed.kind ?? NO_DATA),
    row("Licencja", feed.license ?? NO_DATA),
    row("Atrybucja", feed.attribution ?? NO_DATA),
    row("Adres źródła", link(feed.url)),
    row("Data pobrania", feed.retrievedAt ?? NO_DATA),
    row("Ważność rozkładu", feed.validFrom || feed.validTo ? `${feed.validFrom ?? "?"} - ${feed.validTo ?? "?"}` : NO_DATA),
  ]));
  const heading = (content: string) => {
    const element = document.createElement("h3");
    element.textContent = content;
    return element;
  };
  const note = document.createElement("p");
  note.textContent = `Mapa i adresy: ${OSM_ATTRIBUTION}.`;
  const sources = schoolSources(schoolManifest);
  const noThresholds = sources.length > 0 && sources.every((source) => !source.pointsKind);
  panel.replaceChildren(
    heading("Dane o szkołach i oddziałach"),
    ...(schools.length ? schools : [Object.assign(document.createElement("p"), { textContent: "Brak opublikowanych danych o szkołach." })]),
    ...(noThresholds ? [missingThresholdNotice("p", "warning")] : []),
    heading("Komunikacja publiczna i mapa"), ...feeds, note,
  );
}
