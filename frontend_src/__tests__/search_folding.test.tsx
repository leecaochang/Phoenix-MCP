/** Typed searches fold case and accents the way list searches do, so "kuche" finds "Küche". */
import { afterAll, describe, expect, it } from "vitest";
import en from "../../custom_components/phoenix_mcp/catalogs/en.json";
import fr from "../../custom_components/phoenix_mcp/catalogs/fr.json";
import { primeTranslations } from "../i18n";
import { auditSourceFilterValue } from "../utils/audit_source";

afterAll(() => primeTranslations(en.panel));

describe("audit source search", () => {
  it("maps a friendly name typed without accents to its stored marker", () => {
    primeTranslations(fr.panel, "fr");
    expect(auditSourceFilterValue("generation de donnees")).toBe("ai_task");
    expect(auditSourceFilterValue("DONNÉES")).toBe("ai_task");
    expect(auditSourceFilterValue("images")).toBe("ai_image");
    // "génération" names both Data Generation and Image Generation, so it stays as typed.
    expect(auditSourceFilterValue("generation")).toBe("generation");
    // An address or ambiguous text passes through unchanged.
    expect(auditSourceFilterValue("192.0.2.1")).toBe("192.0.2.1");
  });
});
