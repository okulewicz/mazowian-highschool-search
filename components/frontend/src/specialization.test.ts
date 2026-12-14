import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { parseTagConfig } from "./profile-tags.ts";
import type { ClassView } from "./school-classes.ts";
import { schoolSpecialization } from "./specialization.ts";

const config = parseTagConfig(JSON.parse(readFileSync(new URL("../config/profile-tags.json", import.meta.url), "utf8")));
const make = (id: string, min: number | null, tags: string[]) => ({
  id, code: id, label: id, tags, threshold: { min, max: null, median: null, note: null, kind: "zakwalifikowani", year: "2026", scale: 200 },
}) as unknown as ClassView;

test("needs at least two classes with a threshold", () => {
  assert.equal(schoolSpecialization([make("1A", 150, ["medyczny"]), make("1B", null, ["politechniczny"])], config), null);
});

test("level thresholds: no class stands out", () => {
  const result = schoolSpecialization([make("1A", 150, ["medyczny"]), make("1B", 160, ["politechniczny"])], config)!;
  assert.equal(result.kind, "level");
  assert.match(result.text, /^Progi wyrównane \(150-160 pkt\)/);
});

test("a direction whose classes are clearly higher is the school's specialisation", () => {
  const result = schoolSpecialization([
    make("1A", 180, ["medyczny"]), make("1B", 176, ["medyczny"]), make("1C", 150, ["politechniczny"]), make("1D", 148, ["humanistyczny"]),
  ], config)!;
  assert.equal(result.kind, "focused");
  assert.equal(result.direction, "medyczny");
  assert.deepEqual(result.standout, ["1A", "1B"]);
  assert.match(result.text, /^Specjalność: .+ - średnio 178 pkt wobec 149 pkt/);
});

test("a wide spread without a common direction names the highest class", () => {
  const result = schoolSpecialization([make("1A", 180, ["medyczny", "politechniczny"]), make("1B", 150, ["medyczny", "politechniczny"])], config)!;
  assert.equal(result.kind, "spread");
  assert.equal(result.direction, null);
  assert.match(result.text, /najwyżej: 1A \(180 pkt\)/);
});