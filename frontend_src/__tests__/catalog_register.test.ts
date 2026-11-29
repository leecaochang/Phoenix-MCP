/**
 * What the catalog checks cannot see, comparing whole values only: the informal
 * register in German and Spanish, as Home Assistant writes them, one term for
 * "provider" in Traditional Chinese, and count-neutral forms where the server
 * sends a count without choosing a plural.
 */
import { describe, expect, it } from "vitest";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import da from "../../custom_components/phoenix_mcp/catalogs/da.json";
import de from "../../custom_components/phoenix_mcp/catalogs/de.json";
import es from "../../custom_components/phoenix_mcp/catalogs/es.json";
import fi from "../../custom_components/phoenix_mcp/catalogs/fi.json";
import ko from "../../custom_components/phoenix_mcp/catalogs/ko.json";
import nb from "../../custom_components/phoenix_mcp/catalogs/nb.json";
import pl from "../../custom_components/phoenix_mcp/catalogs/pl.json";
import ru from "../../custom_components/phoenix_mcp/catalogs/ru.json";
import zhHant from "../../custom_components/phoenix_mcp/catalogs/zh-Hant.json";
import ja from "../../custom_components/phoenix_mcp/catalogs/ja.json";
import deConfig from "../../custom_components/phoenix_mcp/translations/de.json";
import esConfig from "../../custom_components/phoenix_mcp/translations/es.json";

function flat(node: unknown, path = ""): [string, string][] {
  if (typeof node === "string") return [[path, node]];
  if (!node || typeof node !== "object") return [];
  return Object.entries(node).flatMap(([key, value]) => flat(value, path ? `${path}.${key}` : key));
}

// Formal address: "Sie" and "Ihr..." capitalized away from a sentence start, where they can only
// mean "you" and "your", and "Ihnen" anywhere; plus the formal imperative ("Wählen Sie").
const SIE_FORMS = /(?<![.!?:;„"\n]\s*)(?<!^)\b(Sie|Ihr|Ihre|Ihren|Ihrem|Ihrer|Ihres)\b|\bIhnen\b|\b\p{Lu}\p{Ll}+en Sie\b/u;
// Formal Spanish: "usted" and the formal imperatives a sentence opens with.
const USTED_FORMS = /\bustedes?\b|(?:^|[.!?:;¿¡]\s*)(Seleccione|Elija|Pulse|Haga|Introduzca|Compruebe|Revise|Abra|Active|Desactive|Asegúrese|Espere|Intente|Vuelva|Cambie|Utilice|Use|Escriba|Añada|Elimine|Cree|Configure|Inicie|Indique|Consulte|Copie|Pegue|Guarde|Instale|Reinicie|Conecte|Defina|Dé|Diga|Vaya|Ponga|Tenga)\b/iu;
// A formal imperative with its pronoun attached, anywhere in a sentence: "Selecciónela" where the
// informal form is "Selecciónala".
const USTED_ENCLITICS = /(?<!\p{L})(?:(?:Selecciónel|Púlsel|Cópiel|Guárdel|Actível|Desactível|Revísel|Configúrel|Instálel|Elimínel|Consúltel|Utilícel|Úsel|Cámbiel|Reiníciel|Elíjal|Añádal|Ábral|Escríbal)[ao]s?)(?!\p{L})/iu;

describe("the reader is addressed informally, as in Home Assistant", () => {
  it.each([
    ["German", [de, deConfig], [SIE_FORMS]],
    ["Spanish", [es, esConfig], [USTED_FORMS, USTED_ENCLITICS]],
  ])("%s uses no formal address", (_name, catalogs, patterns) => {
    // This one is the operator's own message to the agent, not text addressed to the operator.
    const addressed = catalogs.flatMap((catalog) => flat(catalog)).filter(([key]) => key !== "panel.wizard.promptChat");
    expect(addressed.filter(([, value]) => patterns.some((formal) => formal.test(value)))).toEqual([]);
  });

  it("recognizes a formal imperative that carries its pronoun", () => {
    expect(USTED_ENCLITICS.test("Selecciónela de nuevo.")).toBe(true);
    expect(USTED_ENCLITICS.test("Selecciónala de nuevo.")).toBe(false);
  });
});

describe("Home Assistant's own terms", () => {
  it.each([
    ["German AI Task", de, /KI-Aufgabe/],
    ["Japanese integration", ja, /インテグレーション/],
    ["Korean integration", ko, /통합(?! 구성 요소)/],
    ["Korean provider", ko, /공급자|AI 제공자/],
    ["Russian helper type", ru, /[Пп]омощник(?:[ае]|ом)?[ -](?:типа|шаблона|счётчик)/],
    ["Russian provider", ru, /[Пп]оставщик/],
  ])("are used for %s", (_name, catalog, other) => {
    expect(flat(catalog).filter(([, value]) => other.test(value))).toEqual([]);
  });
});

describe("Traditional Chinese", () => {
  it("has one term for a provider in the catalog", () => {
    const values = flat(zhHant);
    expect(values.filter(([, value]) => value.includes("提供方"))).toEqual([]);
    expect(values.filter(([, value]) => value.includes("供應商")).map(([key]) => key)).toEqual(["panel.mesa.vendorBadge"]);
  });

  it("has one term for a provider in the Guide", () => {
    const folder = "frontend_src/guide/topics/zh-Hant";
    const pages = readdirSync(folder).filter((name) => readFileSync(join(folder, name), "utf8").includes("提供方"));
    expect(pages).toEqual([]);
  });
});

describe("the term for an entity", () => {
  const decisions = (catalog: unknown) => flat(catalog).filter(([key]) => /[aA]iDecisions/.test(key));

  it.each([
    ["Danish", da, /enhed/i, /entitet/i],
    ["Norwegian", nb, /enhet/i, /entitet/i],
    ["Finnish", fi, /kohde|kohtee/i, /entiteet/i],
  ])("%s keeps the word for a device or a target out of the Decisions strings", (_name, catalog, wrong, right) => {
    const values = decisions(catalog);
    expect(values.filter(([, value]) => wrong.test(value))).toEqual([]);
    expect(values.filter(([, value]) => right.test(value)).length).toBeGreaterThanOrEqual(6);
  });

  it("is spelled one way in Korean", () => {
    expect(flat(ko).filter(([, value]) => value.includes("엔터티"))).toEqual([]);
  });
});

describe("a count with no plural chosen", () => {
  it.each([["Polish", pl], ["Russian", ru]])("%s puts no counted word after it", (_name, catalog) => {
    const text = catalog as typeof pl;
    for (const value of [
      text.panel.agentchat.progress.waitingApprovals,
      text.panel.health.problemMatterSinglePoint,
      text.panel.health.problemZigbeeSinglePoint,
      text.panel.health.problemZwaveSinglePoint,
    ]) expect(value).not.toMatch(/\{count\}\s*\p{L}/u);
  });
});
