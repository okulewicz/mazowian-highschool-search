import assert from "node:assert/strict";
import test from "node:test";
import { strFromU8, unzipSync } from "fflate";
import { buildComparisonXlsx } from "./comparison-export.ts";
import type { CompareTable } from "./compare.ts";

test("exports comparison rows, notes, and source URLs as an XLSX workbook", () => {
  const table: CompareTable = {
    headers: ["Liceum A: 1A"],
    rows: [{ label: "Oddział", cells: ["1A"] }, { label: "Język", cells: ["angielski\nniemiecki"] }],
    warnings: ["Progi pochodzą z różnych lat."],
    notes: ["Przypis <z danymi>"],
    missingThreshold: true,
  };
  const workbook = unzipSync(buildComparisonXlsx(table, [{
    entry: "Liceum A: 1A", source: "Źródło: szkoła & dane.", url: "https://example.org/source",
  }]));
  const sheet = (name: string) => strFromU8(workbook[name]);

  assert.match(sheet("xl/workbook.xml"), /sheet name="Porównanie"/);
  assert.match(sheet("xl/worksheets/sheet1.xml"), /Liceum A: 1A/);
  assert.match(sheet("xl/worksheets/sheet1.xml"), /angielski\nniemiecki/);
  assert.match(sheet("xl/worksheets/sheet2.xml"), /Progi pochodzą z różnych lat\./);
  assert.match(sheet("xl/worksheets/sheet2.xml"), /Przypis &lt;z danymi&gt;/);
  assert.match(sheet("xl/worksheets/sheet2.xml"), /issues\/121/);
  assert.match(sheet("xl/worksheets/sheet3.xml"), /Źródło: szkoła &amp; dane\./);
  assert.match(sheet("xl/worksheets/sheet3.xml"), /https:\/\/example.org\/source/);
});
