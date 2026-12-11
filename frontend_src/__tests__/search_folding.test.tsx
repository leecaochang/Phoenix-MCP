/** Typed searches fold case and accents the way list searches do, so "kuche" finds "Küche". */
import { afterAll, describe, expect, it } from "vitest";
import en from "../../custom_components/phoenix_mcp/catalogs/en.json";
import fr from "../../custom_components/phoenix_mcp/catalogs/fr.json";
import { primeTranslations } from "../i18n";
import { auditSourceFilter, auditSourceQuery } from "../utils/audit_source";

afterAll(() => primeTranslations(en.panel));

describe("audit source search", () => {
  it("maps a friendly name typed without accents to its stored marker", () => {
    primeTranslations(fr.panel, "fr");
    expect(auditSourceFilter("generation de donnees")).toEqual({ source: "ai_task" });
    expect(auditSourceFilter("DONNÉES")).toEqual({ source: "ai_task" });
    // "génération" names both Data Generation and Image Generation, so it stays as typed.
    expect(auditSourceFilter("generation")).toEqual({ source: "generation" });
    // An address or ambiguous text passes through unchanged.
    expect(auditSourceFilter("192.0.2.1")).toEqual({ source: "192.0.2.1" });
  });

  it("finds Image Generation and Decisions rows by the method that names them", () => {
    primeTranslations(en.panel);
    expect(auditSourceQuery("image gen", "")).toEqual({ ip: "ai_task", method: "ai_task/generate_image" });
    expect(auditSourceQuery("Decisions", "AI_TASK")).toEqual({ ip: "ai_task", method: "ai_task/evaluate" });
    // Another action and one of these sources have no row in common.
    expect(auditSourceQuery("Decisions", "tools/call").ip).toBe("Decisions");
    expect(auditSourceQuery("Voice", "tools/call")).toEqual({ ip: "voice", method: "tools/call" });
    expect(auditSourceQuery("", "")).toEqual({});
  });
});
