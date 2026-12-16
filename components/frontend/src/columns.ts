// Collapsible side columns (issue #163): the filters (left) and the map with the comparison
// tray (right) collapse independently; the choice stays in this browser only.
export const COLUMNS_KEY = "mazowian-columns";
export type ColumnState = { filters: boolean; side: boolean };

// Both columns are expanded unless a valid saved value says otherwise.
export function parseColumnState(raw: string | null): ColumnState {
  try {
    const value = JSON.parse(raw ?? "null") as Record<string, unknown> | null;
    return { filters: value?.filters === true, side: value?.side === true };
  } catch {
    return { filters: false, side: false };
  }
}

type Column = keyof ColumnState;
let apply: ((column: Column, collapsed: boolean) => void) | null = null;

// Used by other views (e.g. zooming to a school) to make sure the right column is visible.
export const setColumnCollapsed = (column: Column, collapsed: boolean): void => apply?.(column, collapsed);

export function setupColumns(layout: HTMLElement): void {
  let state: ColumnState;
  try { state = parseColumnState(localStorage.getItem(COLUMNS_KEY)); } catch { state = parseColumnState(null); }
  const buttons: Record<Column, HTMLButtonElement> = {
    filters: layout.querySelector<HTMLButtonElement>("#toggle-filters")!,
    side: layout.querySelector<HTMLButtonElement>("#toggle-side")!,
  };
  const labels: Record<Column, string> = { filters: "filtry", side: "mapę i porównanie" };
  const render = () => {
    for (const column of ["filters", "side"] as const) {
      const collapsed = state[column];
      layout.classList.toggle(`${column}-collapsed`, collapsed);
      buttons[column].setAttribute("aria-expanded", String(!collapsed));
      buttons[column].setAttribute("aria-label", `${collapsed ? "Pokaż" : "Ukryj"} ${labels[column]}`);
      buttons[column].textContent = (column === "filters") === collapsed ? "›" : "‹";
    }
  };
  apply = (column, collapsed) => {
    if (state[column] === collapsed) return;
    state = { ...state, [column]: collapsed };
    try { localStorage.setItem(COLUMNS_KEY, JSON.stringify(state)); } catch { /* storage unavailable: keep in memory */ }
    render();
  };
  for (const column of ["filters", "side"] as const) buttons[column].addEventListener("click", () => apply?.(column, !state[column]));
  render();
}
