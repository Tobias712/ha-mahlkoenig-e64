/*
 * Mahlkönig E64 WS (local) – dashboard and view strategy.
 *
 * Served and loaded by the integration itself (no manual resource needed).
 *
 *   View in any dashboard:   views: [{ title: Kaffee, path: kaffee,
 *                                     strategy: { type: custom:mahlkoenig-e64 } }]
 *   Whole dashboard:         strategy: { type: custom:mahlkoenig-e64 }
 *
 * Options: device_id (only needed with several grinders).
 *
 * Entities are found through the device registry (platform + translation key),
 * never by entity ID, so renamed entities keep working. Recipes come from the
 * integration's long-term statistics, so newly named recipes appear by themselves.
 */

const DOMAIN = "mahlkoenig_e64_local";
const STRATEGY = "mahlkoenig-e64";
const VERSION = "2";

const TEXT = {
  de: {
    title: "Kaffee",
    noDevice: "Keine Mahlkönig E64 WS (lokal) gefunden. Ist die Integration eingerichtet?",
    currentRecipe: "Aktuelles Rezept",
    lastShot: "Letzter Shot",
    ground: "gemahlen",
    at: "um",
    oclock: "Uhr",
    pending: "Neue Mahlung",
    pendingTail: "Shot-Daten der Waage folgen",
    refresh: "Jetzt abrufen",
    noTargets: "Kein Platz gewählt – keine Sollwerte",
    noGbs: "ohne Grind-by-Sync, daher keine Shot-Daten",
    in: "In (Kaffee)",
    dIn: "Δ In",
    out: "Out (Getränk)",
    dOut: "Δ Out",
    time: "Extraktionszeit",
    grindSetting: "Mahlgrad",
    dTime: "Δ Extraktionszeit",
    ratio: "Brew Ratio (1:x)",
    grindTime: "Mahldauer",
    disc: "Scheibenabstand",
    gbs: "Grind-by-Sync-Empfehlung",
    today: "Heute",
    shots: "Shots",
    grinds: "Mahlungen",
    warning: "Warnung der Mühle",
    alerts: "Aktive Warnungen",
    longTerm: "Langzeit",
    shotsTotal: "Shots gesamt",
    grindsTotal: "Mahlungen gesamt",
    ground_total: "Kaffee gemahlen",
    lastDownload: "Letzter Datenabruf",
    perDayRecipe: "Mahlungen pro Tag nach Rezept (4 Wochen)",
    perDayType: "Mahlungen pro Tag nach Typ (4 Wochen)",
    perWeekRecipe: "Mahlungen pro Woche nach Rezept",
    perWeekType: "Mahlungen pro Woche nach Typ",
    outTime: "Out und Extraktionszeit (Tagesmittel)",
    ratioDay: "Brew Ratio (Tagesmittel)",
    discDay: "Scheibenabstand (Tagesmittel)",
    strategyName: "Mahlkönig E64 (Kaffee)",
    strategyDescription: "Rezept, letzter Shot, Tageszähler und Langzeitstatistik der Mahlkönig E64 WS.",
  },
  en: {
    title: "Coffee",
    noDevice: "No Mahlkönig E64 WS (local) found. Is the integration set up?",
    currentRecipe: "Current recipe",
    lastShot: "Last shot",
    ground: "ground",
    at: "at",
    oclock: "",
    pending: "New grind",
    pendingTail: "shot data from the scale will follow",
    refresh: "Fetch now",
    noTargets: "No slot selected – no targets",
    noGbs: "without Grind-by-Sync, so no shot data",
    in: "In (coffee)",
    dIn: "Δ In",
    out: "Out (beverage)",
    dOut: "Δ Out",
    time: "Shot time",
    grindSetting: "Grind setting",
    dTime: "Δ shot time",
    ratio: "Brew ratio (1:x)",
    grindTime: "Grind time",
    disc: "Disc distance",
    gbs: "Grind-by-Sync recommendation",
    today: "Today",
    shots: "Shots",
    grinds: "Grinds",
    warning: "Grinder warning",
    alerts: "Active alerts",
    longTerm: "Long term",
    shotsTotal: "Shots total",
    grindsTotal: "Grinds total",
    ground_total: "Coffee ground",
    lastDownload: "Last data download",
    perDayRecipe: "Grinds per day by recipe (4 weeks)",
    perDayType: "Grinds per day by type (4 weeks)",
    perWeekRecipe: "Grinds per week by recipe",
    perWeekType: "Grinds per week by type",
    outTime: "Out and shot time (daily mean)",
    ratioDay: "Brew ratio (daily mean)",
    discDay: "Disc distance (daily mean)",
    strategyName: "Mahlkönig E64 (coffee)",
    strategyDescription: "Recipe, last shot, daily counters and long-term statistics of the Mahlkönig E64 WS.",
  },
};

function texts(hass) {
  const lang = (hass.locale && hass.locale.language) || hass.language || "en";
  return lang.toLowerCase().startsWith("de") ? TEXT.de : TEXT.en;
}

function slug(value) {
  const folded = String(value)
    .toLowerCase()
    .replace(/ä/g, "ae")
    .replace(/ö/g, "oe")
    .replace(/ü/g, "ue")
    .replace(/ß/g, "ss");
  return folded.replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "unbenannt";
}

/** Devices of this integration, oldest first. */
function grinderDevices(hass) {
  return Object.values(hass.devices || {}).filter((device) =>
    (device.identifiers || []).some(([domain]) => domain === DOMAIN),
  );
}

function pickDevice(hass, config) {
  const devices = grinderDevices(hass);
  if (config && config.device_id) {
    return devices.find((device) => device.id === config.device_id) || null;
  }
  return devices[0] || null;
}

/** translation_key -> entity_id for one device. */
function entityMap(hass, deviceId) {
  const map = {};
  for (const entry of Object.values(hass.entities || {})) {
    if (entry.device_id === deviceId && entry.platform === DOMAIN && entry.translation_key) {
      if (!map[entry.translation_key]) map[entry.translation_key] = entry.entity_id;
    }
  }
  return map;
}

async function statisticSeries(hass, serial) {
  const prefix = `${DOMAIN}:${slug(serial)}_`;
  let all = [];
  try {
    all = await hass.callWS({ type: "recorder/list_statistic_ids", statistic_type: "sum" });
  } catch (err) {
    return { recipes: [], types: [], prefix };
  }
  const own = all.filter((s) => s.statistic_id.startsWith(prefix));
  const label = (s) => {
    const match = /Mahlungen (.+)$/.exec(s.name || "");
    return match ? match[1] : s.statistic_id.slice(s.statistic_id.lastIndexOf("_") + 1);
  };
  const byName = (a, b) => a.name.localeCompare(b.name);
  return {
    prefix,
    recipes: own
      .filter((s) => s.statistic_id.startsWith(`${prefix}recipe_`))
      .map((s) => ({ entity: s.statistic_id, name: label(s) }))
      .sort(byName),
    types: own
      .filter((s) => s.statistic_id.startsWith(`${prefix}type_`))
      .map((s) => ({ entity: s.statistic_id, name: label(s) }))
      .sort(byName),
  };
}

function tile(entity, name, icon, extra = {}) {
  if (!entity) return null;
  const card = { type: "tile", entity, name, grid_options: { columns: 6 }, ...extra };
  if (icon) card.icon = icon;
  return card;
}

function statsGraph(title, entities, period, days, statTypes, chartType) {
  if (!entities.length) return null;
  return {
    type: "statistics-graph",
    title,
    entities,
    period,
    days_to_show: days,
    stat_types: statTypes,
    chart_type: chartType,
    grid_options: { columns: 12, rows: 5 },
  };
}

function clean(cards) {
  return cards.filter(Boolean);
}

/** Builds the view. Exported for tests through globalThis. */
async function buildView(config, hass) {
  const t = texts(hass);
  const device = pickDevice(hass, config);
  if (!device) {
    return {
      type: "panel",
      cards: [{ type: "markdown", content: `## ☕ ${t.title}\n\n${t.noDevice}` }],
    };
  }
  const e = entityMap(hass, device.id);
  const identifier = (device.identifiers.find(([domain]) => domain === DOMAIN) || [])[1];
  const serial = device.serial_number || identifier || "";
  const stats = await statisticSeries(hass, serial);
  const sid = (name) => `${stats.prefix}${name}`;

  const fmt = (entity, digits) =>
    `{{ (states('${entity}') | float(0) | round(${digits}) | string).replace('.', ',') }}`;
  const recipeLine = e.selected_recipe
    ? `### ☕ ${t.currentRecipe}: {{ states('${e.selected_recipe}') }}\n` +
      // No slot selected (e.g. portafilter detection): no targets to show.
      `{% if not has_value('${e.recipe_dose}') %}<small>${t.noTargets}</small>{% else %}` +
      `{% set dose = states('${e.recipe_dose}') | float(0) %}{% set out = states('${e.recipe_target_yield}') | float(0) %}` +
      `**In** ${fmt(e.recipe_dose, 1)} g  ·  **Out** ${fmt(e.recipe_target_yield, 1)} g  ·  ` +
      `**Ratio** 1:{{ ((out / dose) if dose else 0) | round(1) | string | replace('.', ',') }}  ·  ` +
      `**${t.time}** {{ states('${e.recipe_target_time}') | float(0) | round(0) | int }} s  ·  ` +
      `**${t.grindSetting}** {{ states('${e.recipe_coarseness}') }}{% endif %}`
    : null;
  // Everything in "last shot" belongs to that shot and its own grind. A newer
  // grind whose shot data has not arrived yet is only mentioned.
  const shotRecipe = e.last_shot_recipe || e.last_grind_recipe;
  const shotTime = e.last_shot_time || e.last_grind_time;
  const stamp = (entity) =>
    `{{ as_timestamp(states('${entity}'), 0) | timestamp_custom('%d.%m.%Y ${t.at} %H:%M ${t.oclock}') | trim }}`;
  const pending =
    e.last_grind_time && e.last_shot_time
      ? `{% if as_timestamp(states('${e.last_grind_time}'), 0) > as_timestamp(states('${e.last_shot_time}'), 0) %}` +
        `<br>⏳ ${t.pending} {{ as_timestamp(states('${e.last_grind_time}'), 0) | timestamp_custom('%H:%M') }}` +
        `${e.last_grind_recipe ? ` · {{ states('${e.last_grind_recipe}') }}` : ""}` +
        `${e.last_grind_weight ? ` · ${fmt(e.last_grind_weight, 2)} g` : ""} – ` +
        `{% if state_attr('${e.last_grind_time}', 'grind_by_sync') == false %}${t.noGbs}{% else %}${t.pendingTail}{% endif %}{% endif %}`
      : "";
  const shotHeading =
    `### ☕ ${t.lastShot} „{{ states('${shotRecipe}') }}“\n` +
    `<small>${t.ground} ${stamp(shotTime)}${pending}</small>`;

  // Shown next to the hint only while shot data are pending: downloads the
  // grinder database at once (useful when the automatic trigger missed a shot).
  const refreshTile =
    e.refresh &&
    tile(e.refresh, t.refresh, "mdi:database-refresh", {
      tap_action: { action: "perform-action", perform_action: "button.press", target: { entity_id: e.refresh } },
      icon_tap_action: { action: "perform-action", perform_action: "button.press", target: { entity_id: e.refresh } },
      visibility: e.shot_pending ? [{ condition: "state", entity: e.shot_pending, state: "on" }] : undefined,
      hide_state: true,
      grid_options: { columns: 12 },
    });

  const warningVisible = e.problem
    ? [{ condition: "state", entity: e.problem, state: "on" }]
    : undefined;

  const sections = [
    recipeLine && {
      type: "grid",
      column_span: 3,
      cards: [{ type: "markdown", text_only: true, content: recipeLine, grid_options: { columns: "full" } }],
    },
    {
      type: "grid",
      column_span: 2,
      cards: clean([
        shotTime && {
          type: "markdown",
          text_only: true,
          content: shotHeading,
          grid_options: { columns: "full" },
        },
        refreshTile,
        tile(e.last_shot_dose || e.last_grind_weight, t.in, "mdi:weight-gram"),
        tile(e.last_shot_dose_deviation || e.last_grind_dose_deviation, t.dIn, "mdi:plus-minus-variant"),
        tile(e.last_shot_yield, t.out, "mdi:cup"),
        tile(e.last_shot_yield_deviation, t.dOut, "mdi:plus-minus-variant"),
        tile(e.last_shot_duration, t.time, "mdi:timer-outline"),
        tile(e.last_shot_time_deviation, t.dTime, "mdi:plus-minus-variant"),
        tile(e.last_shot_ratio, t.ratio, "mdi:scale-balance"),
        tile(e.last_shot_grind_duration || e.last_grind_duration, t.grindTime, "mdi:timer-sand"),
        tile(e.last_shot_disc_distance || e.last_grind_disc_distance, t.disc, "mdi:arrow-expand-horizontal"),
        tile(e.predicted_grind_size, t.gbs, "mdi:auto-fix"),
      ]),
    },
    {
      type: "grid",
      cards: clean([
        { type: "heading", heading: t.today, icon: "mdi:calendar-today" },
        tile(e.shots_today, t.shots, "mdi:coffee"),
        tile(e.grinds_today, t.grinds, "mdi:grain"),
        tile(e.problem, t.warning, null, { visibility: warningVisible }),
        tile(e.active_alerts, t.alerts, "mdi:alert-outline", { visibility: warningVisible }),
      ]),
    },
    {
      type: "grid",
      column_span: 3,
      cards: clean([
        { type: "heading", heading: t.longTerm, icon: "mdi:chart-bar" },
        tile(e.shots_total, t.shotsTotal, "mdi:counter"),
        tile(e.grinds_total, t.grindsTotal, "mdi:counter"),
        tile(e.total_ground, t.ground_total, "mdi:sack"),
        tile(e.last_download, t.lastDownload, "mdi:database-sync"),
        statsGraph(t.perDayRecipe, stats.recipes, "day", 28, ["change"], "bar"),
        statsGraph(t.perDayType, stats.types, "day", 28, ["change"], "bar"),
        statsGraph(t.perWeekRecipe, stats.recipes, "week", 112, ["change"], "bar"),
        statsGraph(t.perWeekType, stats.types, "week", 112, ["change"], "bar"),
        statsGraph(
          t.outTime,
          [
            { entity: sid("out"), name: "Out" },
            { entity: sid("shot_time"), name: t.time },
          ],
          "day",
          60,
          ["mean"],
          "line",
        ),
        statsGraph(t.ratioDay, [{ entity: sid("ratio"), name: "Brew Ratio" }], "day", 60, ["mean"], "line"),
        statsGraph(t.discDay, [{ entity: sid("disc_distance"), name: t.disc }], "day", 60, ["mean", "min", "max"], "line"),
      ]),
    },
  ].filter(Boolean);

  return { type: "sections", max_columns: 3, sections };
}

class MahlkoenigE64ViewStrategy extends HTMLElement {
  static async generate(config, hass) {
    return buildView(config, hass);
  }
}

class MahlkoenigE64DashboardStrategy extends HTMLElement {
  static async generate(config, hass) {
    const t = texts(hass);
    const view = { type: `custom:${STRATEGY}` };
    if (config && config.device_id) view.device_id = config.device_id;
    return {
      title: t.title,
      views: [{ title: t.title, path: "kaffee", icon: "mdi:coffee", strategy: view }],
    };
  }
}

if (!customElements.get(`ll-strategy-view-${STRATEGY}`)) {
  customElements.define(`ll-strategy-view-${STRATEGY}`, MahlkoenigE64ViewStrategy);
}
if (!customElements.get(`ll-strategy-dashboard-${STRATEGY}`)) {
  customElements.define(`ll-strategy-dashboard-${STRATEGY}`, MahlkoenigE64DashboardStrategy);
}

window.customStrategies = window.customStrategies || [];
if (!window.customStrategies.some((s) => s.type === STRATEGY)) {
  const lang = (navigator.language || "en").toLowerCase().startsWith("de") ? TEXT.de : TEXT.en;
  window.customStrategies.push({
    type: STRATEGY,
    strategyType: "dashboard",
    name: lang.strategyName,
    description: lang.strategyDescription,
    documentationURL: "https://github.com/Tobias712/ha-mahlkoenig-e64-local#dashboard",
  });
}

globalThis.__mahlkoenigE64 = { buildView, slug, VERSION };
