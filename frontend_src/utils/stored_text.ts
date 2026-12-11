/**
 * Sentences a request was stored with, in the reader's language.
 *
 * The backend keeps its English sentence under `<name>` for agents and logs, and beside it the
 * catalog key and parameters that say the same: `<name>_key` and `<name>_params`, or for a list of
 * sentences a parallel list `<name>_key` of `{ key, params }`. The English shows for a record older
 * than those fields, and for a key or parameters this panel cannot use.
 */

import { hasMessage, localeNumber, rawMessage, t, tn, type Params } from "../i18n";

type Stored = Record<string, unknown>;

const isRecord = (value: unknown): value is Stored => value !== null && typeof value === "object" && !Array.isArray(value);

/** The names that hold a stored sentence, or a list of them. */
const SENTENCES = ["approval_reason", "warning", "warnings", "note", "reason"];
const SIBLINGS = new Set(SENTENCES.flatMap((name) => [`${name}_key`, `${name}_params`]));

/** Whether a field only translates the one beside it, so it is never shown as a row of its own. */
export const isSentenceSibling = (field: string): boolean => SIBLINGS.has(field);

/** One parameter as text: a nested `{ key, params }` in the reader's language, a list joined as the language does. */
function paramText(value: unknown): string | number | null {
  if (typeof value === "string" || typeof value === "number") return value;
  if (Array.isArray(value)) {
    const items = value.map(paramText);
    return items.includes(null) ? null : items.map((item) => (typeof item === "number" ? localeNumber(item) : item)).join(t("common.listSeparator"));
  }
  return isRecord(value) ? catalogText(value.key, value.params) : null;
}

/** The catalog's sentence for a key and parameters, in the plural form of `count`; null when it cannot be said whole. */
function catalogText(key: unknown, params: unknown): string | null {
  if (typeof key !== "string") return null;
  const values: Params = {};
  for (const [name, value] of Object.entries(isRecord(params) ? params : {})) {
    const text = paramText(value);
    if (text !== null) values[name] = text;
  }
  const plural = typeof values.count === "number" && hasMessage(`${key}.other`);
  if (!plural && !hasMessage(key)) return null;
  const needed = rawMessage(plural ? `${key}.other` : key).match(/\{\w+\}/g) ?? [];
  if (needed.some((name) => !(name.slice(1, -1) in values))) return null;
  return plural ? tn(key, values.count as number, values) : t(key, values);
}

/** The sentence stored under `name`, or an empty string. */
export function storedText(record: Stored, name: string): string {
  const english = record[name];
  if (typeof english !== "string" || !english) return "";
  return catalogText(record[`${name}_key`], record[`${name}_params`]) ?? english;
}

/** The sentences stored as a list under `name`. */
export function storedTexts(record: Stored, name: string): string[] {
  const english = record[name];
  if (!Array.isArray(english)) return [];
  const keys = record[`${name}_key`];
  // A list of another length is not the one written with these sentences.
  const said = Array.isArray(keys) && keys.length === english.length ? keys : [];
  return english.flatMap((item: unknown, i) => {
    if (typeof item !== "string" || !item) return [];
    const entry: unknown = said[i];
    return [(isRecord(entry) ? catalogText(entry.key, entry.params) : null) ?? item];
  });
}
