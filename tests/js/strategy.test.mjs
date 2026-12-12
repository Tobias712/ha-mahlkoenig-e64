// Run: node tests/js/strategy.test.mjs  (no dependencies)
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

globalThis.HTMLElement = class {};
const defined = {};
globalThis.customElements = { get: (n) => defined[n], define: (n, c) => (defined[n] = c) };
globalThis.window = globalThis;
Object.defineProperty(globalThis, "navigator", { value: { language: "de-DE" }, configurable: true });
const src = readFileSync(new URL("../../custom_components/mahlkoenig_e64_local/frontend/mahlkoenig-e64-strategy.js", import.meta.url), "utf8");
new Function(src)();

const keys = ["last_grind_time", "last_grind_weight", "last_grind_dose_deviation", "last_grind_recipe", "last_shot_yield",
  "last_shot_yield_deviation", "last_shot_duration", "last_shot_time_deviation", "last_shot_ratio", "last_grind_duration",
  "last_grind_disc_distance", "predicted_grind_size", "shots_today", "grinds_today", "active_alerts", "shots_total",
  "grinds_total", "total_ground", "last_download", "selected_recipe", "recipe_dose", "recipe_target_yield",
  "recipe_target_time", "recipe_coarseness", "last_shot_time", "last_shot_recipe", "last_shot_dose",
  "last_shot_dose_deviation", "last_shot_grind_duration", "last_shot_disc_distance"];
const entities = Object.fromEntries(keys.map((k) => [`sensor.renamed_${k}`, {
  entity_id: `sensor.renamed_${k}`, device_id: "dev1", platform: "mahlkoenig_e64_local", translation_key: k }]));
entities["binary_sensor.renamed_problem"] = { entity_id: "binary_sensor.renamed_problem", device_id: "dev1", platform: "mahlkoenig_e64_local", translation_key: "problem" };
entities["binary_sensor.renamed_shot_pending"] = { entity_id: "binary_sensor.renamed_shot_pending", device_id: "dev1", platform: "mahlkoenig_e64_local", translation_key: "shot_pending" };
entities["button.renamed_refresh"] = { entity_id: "button.renamed_refresh", device_id: "dev1", platform: "mahlkoenig_e64_local", translation_key: "refresh" };
entities["sensor.other"] = { entity_id: "sensor.other", device_id: "dev2", platform: "other", translation_key: "shots_today" };
const hass = (lang) => ({
  locale: { language: lang },
  devices: { dev1: { id: "dev1", identifiers: [["mahlkoenig_e64_local", "A1B2C3"]], serial_number: "A1B2C3" },
             dev2: { id: "dev2", identifiers: [["other", "x"]] } },
  entities,
  callWS: async () => [
    { statistic_id: "mahlkoenig_e64_local:a1b2c3_grinds", name: "E64 WS A1B2C3 Mahlungen", source: "mahlkoenig_e64_local" },
    { statistic_id: "mahlkoenig_e64_local:a1b2c3_type_single", name: "E64 WS A1B2C3 Mahlungen Single" },
    { statistic_id: "mahlkoenig_e64_local:a1b2c3_type_double", name: "E64 WS A1B2C3 Mahlungen Double" },
    { statistic_id: "mahlkoenig_e64_local:a1b2c3_recipe_espresso", name: "E64 WS A1B2C3 Mahlungen Espresso" },
    { statistic_id: "sensor.unrelated", name: "x" },
  ],
});

const { buildView } = globalThis.__mahlkoenigE64;
const view = await buildView({}, hass("de"));
assert.equal(view.type, "sections");
const json = JSON.stringify(view);
assert.ok(!json.includes("sensor.other"), "foreign device must not be used");
assert.ok(json.includes("sensor.renamed_last_shot_yield"), "found by translation key");
assert.ok(json.includes("Aktuelles Rezept"));
// "last shot" uses the shot's own grind, not the newest grind
assert.ok(json.includes("sensor.renamed_last_shot_dose"));
assert.ok(!json.includes('"entity":"sensor.renamed_last_grind_weight"'), "In tile must come from the shot");
assert.ok(json.includes("Shot-Daten der Waage folgen"), "hint for a newer grind");
assert.ok(json.includes("ohne Grind-by-Sync"), "hint for grinds without Grind-by-Sync");
assert.ok(json.includes("keine Sollwerte"), "no zeros without a selected slot");
const cards = view.sections.flatMap((s) => s.cards);
const graphs = cards.filter((c) => c.type === "statistics-graph");
assert.deepEqual(graphs[0].entities, [{ entity: "mahlkoenig_e64_local:a1b2c3_recipe_espresso", name: "Espresso" }]);
assert.deepEqual(graphs[1].entities.map((e) => e.name), ["Double", "Single"]);
assert.equal(graphs.length, 7);
const warning = cards.find((c) => c.entity === "binary_sensor.renamed_problem");
assert.deepEqual(warning.visibility, [{ condition: "state", entity: "binary_sensor.renamed_problem", state: "on" }]);

const en = await buildView({}, hass("en-GB"));
assert.ok(JSON.stringify(en).includes("Current recipe"));

const none = await buildView({ device_id: "missing" }, hass("de"));
assert.equal(none.type, "panel");

const dash = await defined["ll-strategy-dashboard-mahlkoenig-e64"].generate({}, hass("de"));
const refresh = view.sections.flatMap((x) => x.cards).find((c) => c.entity === "button.renamed_refresh");
assert.ok(refresh, "refresh button next to the hint");
assert.equal(refresh.tap_action.perform_action, "button.press");
assert.deepEqual(refresh.visibility, [{ condition: "state", entity: "binary_sensor.renamed_shot_pending", state: "on" }]);
assert.equal(dash.views[0].strategy.type, "custom:mahlkoenig-e64");
assert.ok(window.customStrategies.some((s) => s.type === "mahlkoenig-e64"));
console.log("strategy tests passed");
