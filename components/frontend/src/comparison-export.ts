import { strToU8, zipSync } from "fflate";
import type { CompareTable } from "./compare.ts";
import { NO_THRESHOLD_TEXT, REPORT_PROMPT, REPORT_URL } from "./school-classes.ts";

export type ComparisonSource = { entry: string; source: string; url: string | null };

function escapeXml(value: string): string {
  return value
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/g, "\uFFFD")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&apos;");
}

function columnName(index: number): string {
  let name = "";
  for (let value = index + 1; value > 0; value = Math.floor((value - 1) / 26)) {
    name = String.fromCharCode(65 + (value - 1) % 26) + name;
  }
  return name;
}

function worksheetXml(rows: string[][]): string {
  const columns = Math.max(1, ...rows.map((row) => row.length));
  const cells = rows.map((row, rowIndex) => {
    const number = rowIndex + 1;
    return `<row r="${number}">${row.map((value, columnIndex) => {
      const reference = `${columnName(columnIndex)}${number}`;
      return `<c r="${reference}" t="inlineStr"><is><t xml:space="preserve">${escapeXml(value)}</t></is></c>`;
    }).join("")}</row>`;
  }).join("");
  const lastColumn = columnName(columns - 1);
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
    `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">` +
    `<dimension ref="A1:${lastColumn}${rows.length}"/>` +
    `<sheetViews><sheetView workbookViewId="0"><pane xSplit="1" ySplit="1" topLeftCell="B2" activePane="bottomRight" state="frozen"/></sheetView></sheetViews>` +
    `<cols>${Array.from({ length: columns }, (_, index) =>
      `<col min="${index + 1}" max="${index + 1}" width="${index === 0 ? 32 : 28}" customWidth="1"/>`).join("")}</cols>` +
    `<sheetData>${cells}</sheetData></worksheet>`;
}

export function buildComparisonXlsx(table: CompareTable, sources: ComparisonSource[]): Uint8Array {
  const comparisonRows = [
    ["Cecha", ...table.headers],
    ...table.rows.map((row) => [row.label, ...row.cells]),
  ];
  const noteRows = [["Rodzaj", "Treść"]];
  noteRows.push(...table.warnings.map((warning) => ["Ostrzeżenie", warning]));
  noteRows.push(...table.notes.map((note) => ["Przypis", note]));
  if (table.missingThreshold) {
    noteRows.push(["Brak oficjalnych progów", `${NO_THRESHOLD_TEXT} ${REPORT_PROMPT} ${REPORT_URL}`]);
  }
  if (noteRows.length === 1) noteRows.push(["Informacja", "Brak dodatkowych uwag."]);
  const sourceRows = [
    ["Oddział", "Źródło danych", "Adres źródłowy"],
    ...sources.map((source) => [source.entry, source.source, source.url ?? ""]),
  ];
  const worksheetFiles = [comparisonRows, noteRows, sourceRows].map((rows) => strToU8(worksheetXml(rows)));
  const files: Record<string, Uint8Array> = {
    "[Content_Types].xml": strToU8(
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
      `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">` +
      `<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>` +
      `<Default Extension="xml" ContentType="application/xml"/>` +
      `<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>` +
      `<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>` +
      `<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>` +
      `<Override PartName="/xl/worksheets/sheet3.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>` +
      `</Types>`
    ),
    "_rels/.rels": strToU8(
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
      `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">` +
      `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>` +
      `</Relationships>`
    ),
    "xl/workbook.xml": strToU8(
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
      `<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">` +
      `<sheets><sheet name="Porównanie" sheetId="1" r:id="rId1"/><sheet name="Uwagi" sheetId="2" r:id="rId2"/><sheet name="Źródła" sheetId="3" r:id="rId3"/></sheets>` +
      `</workbook>`
    ),
    "xl/_rels/workbook.xml.rels": strToU8(
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
      `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">` +
      `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>` +
      `<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>` +
      `<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet3.xml"/>` +
      `</Relationships>`
    ),
    "xl/worksheets/sheet1.xml": worksheetFiles[0],
    "xl/worksheets/sheet2.xml": worksheetFiles[1],
    "xl/worksheets/sheet3.xml": worksheetFiles[2],
  };
  return zipSync(files, { level: 6 });
}
