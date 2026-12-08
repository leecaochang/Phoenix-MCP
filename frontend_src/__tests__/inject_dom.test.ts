import { describe, it, expect } from "vitest";
import {
  applyRuleButton,
  areaIdFromPath,
  BTN_CLASS,
  deepQueryAll,
  pageRoot,
  deviceIdFromPath,
  extractEntityId,
  integrationDomainFromPath,
  isSelfMutation,
  nameInsertionPoint,
  onEntityPage,
  personEntityId,
  SUBPAGE_SURFACES,
  WIDEN_STYLE_ID,
} from "../inject/dom";

describe("onEntityPage", () => {
  it("matches the config list pages we inject into", () => {
    expect(onEntityPage("/config/entities")).toBe(true);
    expect(onEntityPage("/config/automation/dashboard")).toBe(true);
    expect(onEntityPage("/config/script/edit/123")).toBe(true);
    expect(onEntityPage("/config/scene/dashboard")).toBe(true);
    expect(onEntityPage("/config/helpers")).toBe(true);
    expect(onEntityPage("/config/person")).toBe(true);
  });

  it("ignores pages that are not entity data tables", () => {
    expect(onEntityPage("/lovelace/0")).toBe(false);
    expect(onEntityPage("/config/dashboard")).toBe(false);
    expect(onEntityPage("/config/areas/dashboard")).toBe(false);
    expect(onEntityPage("/config/devices/dashboard")).toBe(false);
    // The three subpage surfaces are decorated in their HEADER, not per row, so
    // they must not be treated as entity tables even though they are injected.
    expect(onEntityPage("/config/integrations/integration/hue")).toBe(false);
    expect(onEntityPage("/config/devices/device/abc123")).toBe(false);
    expect(onEntityPage("/config/areas/area/kitchen")).toBe(false);
  });
});

describe("areaIdFromPath", () => {
  it("extracts the area_id from an area detail URL", () => {
    expect(areaIdFromPath("/config/areas/area/office")).toBe("office");
    expect(areaIdFromPath("/config/areas/area/living_room/")).toBe("living_room");
  });

  it("returns null when not on an area detail page", () => {
    expect(areaIdFromPath("/config/areas/dashboard")).toBeNull();
    expect(areaIdFromPath("/config/entities")).toBeNull();
  });

  it("names no target, rather than throwing, for a stray percent sign", () => {
    expect(areaIdFromPath("/config/areas/area/%ZZ")).toBeNull();
    expect(deviceIdFromPath("/config/devices/device/100%")).toBeNull();
    expect(integrationDomainFromPath("/config/integrations/integration/%")).toBeNull();
  });
});

describe("deviceIdFromPath", () => {
  it("extracts the device_id from a device detail URL", () => {
    expect(deviceIdFromPath("/config/devices/device/a1b2c3")).toBe("a1b2c3");
    expect(deviceIdFromPath("/config/devices/device/a1b2c3/")).toBe("a1b2c3");
  });

  it("returns null when not on a device detail page", () => {
    expect(deviceIdFromPath("/config/devices/dashboard")).toBeNull();
    expect(deviceIdFromPath("/config/areas/area/kitchen")).toBeNull();
    expect(deviceIdFromPath("/config/entities")).toBeNull();
  });
});

describe("integrationDomainFromPath", () => {
  it("extracts the domain from an integration detail URL", () => {
    expect(integrationDomainFromPath("/config/integrations/integration/hue")).toBe("hue");
    expect(integrationDomainFromPath("/config/integrations/integration/yale_access_bluetooth/")).toBe(
      "yale_access_bluetooth",
    );
  });

  it("returns null when not on an integration detail page", () => {
    expect(integrationDomainFromPath("/config/integrations")).toBeNull();
    expect(integrationDomainFromPath("/config/devices/device/abc")).toBeNull();
  });
});

describe("the three subpage extractors do not overlap", () => {
  // Each page must be claimed by exactly one scope. The scan loop tries them in
  // order and takes the first that answers, so an extractor matching another
  // scope's page would decorate it with the wrong level.
  const extractors = { device: deviceIdFromPath, area: areaIdFromPath, integration: integrationDomainFromPath };
  const pages = {
    device: "/config/devices/device/abc123",
    area: "/config/areas/area/kitchen",
    integration: "/config/integrations/integration/hue",
  };

  for (const [owner, path] of Object.entries(pages)) {
    it(`only the ${owner} extractor claims its own page`, () => {
      for (const [scope, fn] of Object.entries(extractors)) {
        if (scope === owner) expect(fn(path)).not.toBeNull();
        else expect(fn(path)).toBeNull();
      }
    });
  }
});

describe("SUBPAGE_SURFACES", () => {
  // The scope-to-extractor pairing type-checks perfectly when wrong: every
  // extractor has the same signature, so a device entry pointed at the area
  // extractor compiles. The result is a button that never appears on device
  // pages and appears with the WRONG level on area pages.
  it("each surface's extractor claims its own sample page", () => {
    for (const { scope, keyFromPath, samplePath } of SUBPAGE_SURFACES) {
      expect(keyFromPath(samplePath), `${scope} extractor did not claim its own page`).not.toBeNull();
    }
  });

  it("no surface's extractor claims another surface's page", () => {
    for (const mine of SUBPAGE_SURFACES) {
      for (const other of SUBPAGE_SURFACES) {
        if (mine.scope === other.scope) continue;
        expect(
          mine.keyFromPath(other.samplePath),
          `${mine.scope} extractor also claimed the ${other.scope} page`,
        ).toBeNull();
      }
    }
  });

  it("no surface claims an entity data-table page", () => {
    // Those are decorated per row instead, so a subpage scope matching one would
    // put a single header button on a list of many entities.
    for (const { scope, keyFromPath } of SUBPAGE_SURFACES) {
      for (const path of ["/config/entities", "/config/automation/dashboard", "/config/helpers"]) {
        expect(keyFromPath(path), `${scope} extractor claimed ${path}`).toBeNull();
      }
    }
  });
});

describe("nameInsertionPoint", () => {
  function iconCellWith(...extra: Element[]): HTMLElement {
    const c = document.createElement("div");
    c.setAttribute("role", "cell");
    c.className = "mdc-data-table__cell mdc-data-table__cell--icon";
    c.appendChild(document.createElement("ha-state-icon"));
    extra.forEach((e) => c.appendChild(e));
    return c;
  }
  function textCell(text: string): HTMLElement {
    const c = document.createElement("div");
    c.setAttribute("role", "cell");
    c.className = "mdc-data-table__cell";
    c.textContent = text;
    return c;
  }

  it("inserts into the icon's cell, right after the icon", () => {
    const iconC = iconCellWith();
    const device = textCell("Front Door"); // the next cell (Device) must NOT win
    const row = document.createElement("div");
    row.append(iconC, device);
    const point = nameInsertionPoint(row)!;
    expect(point.parent).toBe(iconC);
    const iconEl = iconC.querySelector("ha-state-icon");
    expect(point.before).toBe(iconEl?.nextSibling ?? null);
  });

  it("places after the icon even when the name shares the icon's cell", () => {
    const nameEl = document.createElement("span"); // component-rendered name in the same cell
    const iconC = iconCellWith(nameEl);
    const row = document.createElement("div");
    row.append(iconC, textCell("Outside"));
    const point = nameInsertionPoint(row)!;
    expect(point.parent).toBe(iconC);
    expect(point.before).toBe(nameEl); // icon.nextSibling === the name element
  });

  it("returns null when there is no icon yet (so a later scan retries)", () => {
    const a = textCell("X");
    const b = textCell("Y");
    const row = document.createElement("div");
    row.append(a, b);
    expect(nameInsertionPoint(row)).toBeNull();
  });
});

describe("HA 20260826.7 insertion anchors", () => {
  it.each(["ha-entity-id-icon", "ha-svg-icon"])("accepts %s", (tag) => {
    const row = document.createElement("div");
    row.innerHTML = `<div role="cell"><${tag}></${tag}></div>`;
    expect(nameInsertionPoint(row)?.parent).toBe(row.firstElementChild);
  });

  it("inserts outside the automation icon's badge wrapper", () => {
    const row = document.createElement("div");
    row.innerHTML = '<div role="cell"><div><ha-state-icon></ha-state-icon><ha-svg-icon></ha-svg-icon></div></div>';
    const point = nameInsertionPoint(row)!;
    const button = document.createElement("button");
    expect(() => point.parent.insertBefore(button, point.before)).not.toThrow();
    expect(point.parent.lastElementChild).toBe(button);
    expect(button.previousElementSibling?.tagName).toBe("DIV");
  });
});

describe("personEntityId", () => {
  it("does not guess from names or accept ambiguous or non-person identities", () => {
    const row = document.createElement("ha-list-item");
    expect(personEntityId(row, {})).toBeNull();
    const badge = document.createElement("ha-person-badge");
    row.appendChild(badge);
    Object.assign(badge, { person: { name: "Example" } });
    expect(personEntityId(row, { "person.example": { attributes: {} } })).toBeNull();
    Object.assign(badge, { person: { id: "stable-id" } });
    const state = { attributes: { id: "stable-id" } };
    expect(personEntityId(row, { "sensor.example": state })).toBeNull();
    expect(personEntityId(row, { "person.a": state, "person.b": state })).toBeNull();
    expect(personEntityId(row, { "person.renamed": state })).toBe("person.renamed");
  });
});

describe("extractEntityId", () => {
  function row(props: Record<string, unknown>, attrs: Record<string, string> = {}): HTMLElement {
    const el = document.createElement("div");
    Object.assign(el, props);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    return el;
  }

  it("reads a valid entity_id from the .rowId property", () => {
    expect(extractEntityId(row({ rowId: "automation.morning" }))).toBe("automation.morning");
    expect(extractEntityId(row({ rowId: "input_boolean.guest_mode" }))).toBe("input_boolean.guest_mode");
  });

  it("falls back to data attributes", () => {
    expect(extractEntityId(row({}, { "data-row-id": "script.run" }))).toBe("script.run");
  });

  it("returns null for non-entity ids, so the feature self-disables (no oracle)", () => {
    expect(extractEntityId(row({ rowId: "12345" }))).toBeNull();        // numeric row id
    expect(extractEntityId(row({ rowId: "8d1fconfigentry" }))).toBeNull(); // config-entry id (no dot)
    expect(extractEntityId(row({}))).toBeNull();                         // nothing present
  });
});

describe("isSelfMutation", () => {
  function ourButton(): HTMLElement {
    const b = document.createElement("button");
    b.className = BTN_CLASS;
    return b;
  }
  function widenStyle(): HTMLElement {
    const s = document.createElement("style");
    s.id = WIDEN_STYLE_ID;
    return s;
  }
  function rec(p: { target?: Node; added?: Node[]; removed?: Node[] }): MutationRecord {
    return {
      target: p.target ?? document.createElement("div"),
      addedNodes: (p.added ?? []) as unknown as NodeList,
      removedNodes: (p.removed ?? []) as unknown as NodeList,
    } as MutationRecord;
  }

  it("treats our own glyph swap (textContent on the button) as self", () => {
    const btn = ourButton();
    // applyButtonState swapping +/check: childList churn whose target is our button.
    const r = rec({ target: btn, added: [document.createTextNode("+")], removed: [document.createTextNode("✓")] });
    expect(isSelfMutation([r])).toBe(true);
  });

  it("treats our button being inserted, and the width style appended, as self", () => {
    const cell = document.createElement("div");
    const sr = document.createElement("div");
    expect(
      isSelfMutation([
        rec({ target: cell, added: [ourButton()] }),
        rec({ target: sr, added: [widenStyle()] }),
      ])
    ).toBe(true);
  });

  it("treats HA removing our button as NOT self, so a later scan re-adds it", () => {
    const cell = document.createElement("div");
    expect(isSelfMutation([rec({ target: cell, removed: [ourButton()] })])).toBe(false);
  });

  it("treats a genuine HA row re-render (foreign nodes) as NOT self", () => {
    const tbody = document.createElement("div");
    const foreignRow = document.createElement("div"); // not our button/style
    expect(isSelfMutation([rec({ target: tbody, added: [foreignRow] })])).toBe(false);
  });

  it("is NOT self when a batch mixes our writes with a foreign change", () => {
    const cell = document.createElement("div");
    expect(
      isSelfMutation([
        rec({ target: cell, added: [ourButton()] }), // self
        rec({ target: cell, added: [document.createElement("span")] }), // foreign
      ])
    ).toBe(false);
  });
});

describe("pageRoot", () => {
  it("finds the page area through Home Assistant's shadow roots", () => {
    const app = document.createElement("home-assistant");
    const main = document.createElement("home-assistant-main");
    const resolver = document.createElement("partial-panel-resolver");
    app.attachShadow({ mode: "open" }).appendChild(main);
    main.attachShadow({ mode: "open" }).appendChild(resolver);
    document.body.appendChild(app);
    expect(pageRoot()).toBe(resolver);
    app.remove();
  });

  it("falls back to the document when the path is missing", () => {
    expect(pageRoot()).toBe(document);
  });
});

describe("deepQueryAll", () => {
  it("pierces open shadow roots to find the data table", () => {
    const host = document.createElement("div");
    document.body.appendChild(host);
    const sr = host.attachShadow({ mode: "open" });
    const table = document.createElement("ha-data-table");
    sr.appendChild(table);

    expect(deepQueryAll("ha-data-table")).toContain(table);
    host.remove();
  });

  it("returns empty when the anchor is absent (graceful no-op)", () => {
    expect(deepQueryAll("ha-nonexistent-table-xyz")).toEqual([]);
  });
});

it("anchors HA 2026.7 state-less rows to their domain icon and ignores status icons", () => {
  const row = document.createElement("div");
  row.innerHTML = '<div role="cell"><ha-domain-icon></ha-domain-icon></div><div role="cell">Disabled</div><div role="cell"><ha-svg-icon></ha-svg-icon></div>';
  expect(nameInsertionPoint(row)?.parent).toBe(row.firstElementChild);
  row.firstElementChild!.replaceChildren();
  expect(nameInsertionPoint(row)).toBeNull();
});


it("places the guardrail button after the icon when HA selection mode adds a checkbox cell", () => {
  const row = document.createElement("div");
  row.innerHTML = '<div role="cell" class="mdc-data-table__cell--checkbox"><ha-checkbox></ha-checkbox></div><div role="cell" id="icon"><span><ha-state-icon></ha-state-icon></span></div><div role="cell">Name</div>';
  const point = nameInsertionPoint(row);
  expect(point?.parent.id).toBe("icon");
  expect(point?.before).toBeNull();
});

describe("applyRuleButton", () => {
  it("relabels a button whose rule is unchanged when its label changes", () => {
    const btn = document.createElement("button");
    expect(applyRuleButton(btn, null, "Set a guardrail for light.x")).toBe(true);
    expect(applyRuleButton(btn, null, "Set a guardrail for light.x")).toBe(false);
    // A language change re-scans with the same rule.
    expect(applyRuleButton(btn, null, "Leitplanke festlegen")).toBe(true);
    expect(btn.getAttribute("aria-label")).toBe("Leitplanke festlegen");
    expect(btn.title).toBe("Leitplanke festlegen");
    expect(btn.dataset.phxState).toBe("none");
  });

  it("draws one hidden icon: an outline with no rule, filled in the rule's color with one", () => {
    const btn = document.createElement("button");
    applyRuleButton(btn, null, "none");
    const outline = btn.querySelector("svg path")!;
    expect(btn.querySelectorAll("svg")).toHaveLength(1);
    expect(btn.querySelector("svg")!.getAttribute("aria-hidden")).toBe("true");
    expect(outline.getAttribute("fill")).toBe("none");

    expect(applyRuleButton(btn, "hide", "hidden")).toBe(true);
    expect(btn.dataset.phxState).toBe("hide");
    // The old icon is replaced, never stacked.
    expect(btn.querySelectorAll("svg")).toHaveLength(1);
    const filled = btn.querySelector("svg path")!;
    expect(filled.getAttribute("fill")).toContain("--error-color");
    expect(filled.getAttribute("stroke")).toBe(filled.getAttribute("fill"));
    expect(btn.style.borderColor).toContain("--error-color");
  });

  it("gives each rule its own color", () => {
    const fills = (["allow", "confirm", "read_only", "hide"] as const).map((mode) => {
      const btn = document.createElement("button");
      applyRuleButton(btn, mode, mode);
      return btn.querySelector("svg path")!.getAttribute("fill");
    });
    expect(new Set(fills).size).toBe(4);
  });
});
