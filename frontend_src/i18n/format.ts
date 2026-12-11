// Shared presentation formatting for the panel and injected bundles.
// Phoenix's selected language supplies defaults; explicit HA profile choices
// override them. Machine values and protocol payloads never use these helpers.
// First day of week has no consumer: Phoenix has no calendar or week-based UI.
// This module must not import api.ts or index.ts (which installs its state).

/** Formatting preferences from HA's FrontendLocaleData. */
export interface HassLocale {
  language?: string;
  number_format?: string;
  time_format?: string;
  date_format?: string;
  time_zone?: string;
}

interface HassLike {
  language?: string;
  locale?: HassLocale;
  config?: { time_zone?: string };
}

let dateLocale: string | undefined;
let pluralLocale: string | undefined;
let numberLocale: string | string[] | undefined;
let numberGrouping = true;
let hour12: boolean | undefined;
let dateFormat = "language";
let timeZone: string | undefined;
let compactFormatter: ((value: number) => string) | null = null;
let collator: Intl.Collator | null = null;
let pluralRules: Intl.PluralRules | null = null;
let preferenceSignature: string | null = null;
const dateFormatters = new Map<string, Intl.DateTimeFormat>();

/** Keep regional/script tags even when Phoenix has no matching translation. */
export function validFormatLocale(value: unknown): string | undefined {
  if (typeof value !== "string" || !value.trim()) return undefined;
  try {
    return Intl.getCanonicalLocales(value.trim().replace(/_/g, "-"))[0];
  } catch {
    return undefined;
  }
}

/** HA's numberFormatToLocale, including the ungrouped English `none` mode. */
function resolveNumberLocale(format: string | undefined, language: string | undefined): string | string[] | undefined {
  switch (format) {
    case "comma_decimal": return ["en-US", "en"];
    case "decimal_comma": return ["de", "es", "it"];
    case "space_comma": return ["fr", "sv", "cs"];
    case "quote_decimal": return ["de-CH"];
    case "none": return "en-US";
    case "system": return undefined;
    default: return language;
  }
}

function resolveHour12(format: string | undefined, language: string | undefined): boolean | undefined {
  if (format === "12") return true;
  if (format === "24") return false;
  if (format !== "language" && format !== "system") return undefined;
  return new Intl.DateTimeFormat(format === "system" ? undefined : language, {
    hour: "numeric",
  }).resolvedOptions().hour12;
}

function validTimeZone(value: unknown): string | undefined {
  if (typeof value !== "string" || !value) return undefined;
  try {
    return new Intl.DateTimeFormat("en", { timeZone: value }).resolvedOptions().timeZone;
  } catch {
    return undefined;
  }
}

/** Adopt presentation preferences; catalogLanguage controls grammar only. */
export function setFormatLocale(hass: unknown, language?: string, catalogLanguage?: string): boolean {
  const h = (hass ?? {}) as HassLike;
  const locale = h.locale ?? {};
  const inputSignature = JSON.stringify([language, catalogLanguage, h.language, locale.language, locale.number_format, locale.time_format, locale.date_format, locale.time_zone, h.config?.time_zone]);
  if (inputSignature === preferenceSignature) return false;
  preferenceSignature = inputSignature;
  const before = formatSignature();
  dateLocale = validFormatLocale(language) ?? validFormatLocale(locale.language) ?? validFormatLocale(h.language);
  pluralLocale = validFormatLocale(catalogLanguage) ?? dateLocale;
  numberLocale = resolveNumberLocale(locale.number_format, dateLocale);
  numberGrouping = locale.number_format !== "none";
  hour12 = resolveHour12(locale.time_format, dateLocale);
  dateFormat = ["system", "DMY", "MDY", "YMD"].includes(locale.date_format ?? "")
    ? locale.date_format! : "language";
  const localZone = validTimeZone(new Intl.DateTimeFormat().resolvedOptions().timeZone);
  const serverZone = validTimeZone(h.config?.time_zone);
  timeZone = locale.time_zone === "server"
    ? serverZone ?? localZone ?? "UTC"
    : localZone ?? serverZone ?? "UTC";
  if (formatSignature() === before) return false;
  compactFormatter = null;
  collator = null;
  pluralRules = null;
  dateFormatters.clear();
  return true;
}

// A format-only change must repaint without fetching another catalog.
export function formatSignature(): string {
  return JSON.stringify([dateLocale, pluralLocale, numberLocale, numberGrouping, hour12, dateFormat, timeZone]);
}

export function getFormatLocale(): string | undefined {
  return dateLocale;
}

type FormatterKind = "date" | "shortDate" | "clock" | "time" | "dateTime" | "shortDateTime";

function dateFormatter(kind: FormatterKind): Intl.DateTimeFormat {
  let formatter = dateFormatters.get(kind);
  if (!formatter) {
    const isDate = kind === "date" || kind === "shortDate";
    const time: Intl.DateTimeFormatOptions = {
      hour: "2-digit", minute: "2-digit", ...(kind === "time" || kind === "dateTime" ? { second: "2-digit" } : {}),
      ...(hour12 === undefined ? {} : { hourCycle: hour12 ? "h12" : "h23" }),
    };
    const date: Intl.DateTimeFormatOptions = {
      month: "numeric", day: "numeric", ...(kind === "date" || kind === "dateTime" ? { year: "numeric" } : {}),
    };
    // Date and time in one formatter, so the locale's own pattern joins them.
    const options = kind === "dateTime" || kind === "shortDateTime" ? { ...date, ...time } : isDate ? date : time;
    formatter = new Intl.DateTimeFormat(isDate && dateFormat === "system" ? undefined : dateLocale, {
      ...options, timeZone,
    });
    dateFormatters.set(kind, formatter);
  }
  return formatter;
}

function formatDate(date: Date, short = false): string {
  const formatter = dateFormatter(short ? "shortDate" : "date");
  if (dateFormat === "language" || dateFormat === "system") return formatter.format(date);
  // Match HA's numeric-date override: retain locale digits and separators,
  // reorder the calendar fields. The compact form omits the year.
  const parts = formatter.formatToParts(date);
  const value = (type: string) => parts.find(part => part.type === type)?.value;
  const fields = dateFormat === "DMY" ? ["day", "month", "year"]
    : dateFormat === "YMD" ? ["year", "month", "day"] : ["month", "day", "year"];
  const separator = value("literal") ?? "/";
  const last = parts[parts.length - 1];
  const suffix = last?.type === "literal" && !(dateLocale === "bg" && dateFormat === "YMD") ? last.value : "";
  return fields.filter(field => !short || field !== "year").map(value).join(separator) + suffix;
}

/**
 * What the language's own date and time pattern puts between the two, for a date
 * built by hand. That text can open with the punctuation closing the date
 * (German "4.3., 22:05"), which `shown` already ends with.
 */
function dateTimeJoin(date: Date, kind: FormatterKind, shown: string): string {
  const parts = dateFormatter(kind).formatToParts(date);
  const before = parts[parts.findIndex((part) => part.type === "hour" || part.type === "dayPeriod") - 1];
  if (before?.type !== "literal") return " ";
  for (let overlap = before.value.length; overlap > 0; overlap--) {
    if (shown.endsWith(before.value.slice(0, overlap))) return before.value.slice(overlap);
  }
  return before.value;
}

/** Date only, in the selected zone and calendar order. */
export function localeDate(iso: string | number | Date): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? String(iso) : formatDate(date);
}

/** Numeric date and time, independently respecting both profile preferences. */
export function localeDateTime(iso: string | number | Date): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return String(iso);
  if (dateFormat === "language") return dateFormatter("dateTime").format(date);
  const shown = formatDate(date);
  return `${shown}${dateTimeJoin(date, "dateTime", shown)}${dateFormatter("time").format(date)}`;
}

/** Month, day and time for the narrow audit table. */
export function localeDateTimeShort(iso: string | number | Date): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return String(iso);
  if (dateFormat === "language") return dateFormatter("shortDateTime").format(date);
  const shown = formatDate(date, true);
  return `${shown}${dateTimeJoin(date, "shortDateTime", shown)}${dateFormatter("clock").format(date)}`;
}

/** Wall clock, hours and minutes only. */
export function localeClock(ts: string | number | Date): string {
  const date = new Date(ts);
  return Number.isNaN(date.getTime()) ? String(ts) : dateFormatter("clock").format(date);
}

/** A plain number, grouped per the operator's HA number-format preference. */
/** A country's name from its ISO 3166 code in this language, from the browser's own region names. */
export function regionName(code: string, language: string): string {
  try {
    return new Intl.DisplayNames([language], { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}

/** A whole percentage, 0 to 100, as the reader's locale writes one ("60%", "60 %"). */
export function localePercent(percent: number): string {
  return wordFormatter({ style: "percent", maximumFractionDigits: 0 })(percent / 100);
}

/** The decimal separator the panel writes numbers with, as Home Assistant's number format chooses. */
export function decimalSeparator(): string {
  return (1.5).toLocaleString(numberLocale, { useGrouping: false }).replace(/[0-9]/g, "") || ".";
}

export function localeNumber(value: number): string {
  // Preserve numeric evidence in interpolated summaries; Intl's default of
  // three fractional digits can otherwise turn a small nonzero value into 0.
  return value.toLocaleString(numberLocale, { useGrouping: numberGrouping ? undefined : false, maximumSignificantDigits: 21 });
}

/**
 * A formatter for a number that carries words (a unit, a short magnitude). Home Assistant's number
 * format only chooses separators, through a stand-in locale of another language, so the words come
 * from the panel's language and the separators are taken from that stand-in.
 */
function wordFormatter(options: Intl.NumberFormatOptions): (value: number) => string {
  // Languages such as Spanish leave a four-digit number ungrouped; the stand-in decides that too.
  const useGrouping = !numberGrouping ? false
    : new Intl.NumberFormat(numberLocale).formatToParts(1111).some((p) => p.type === "group") ? "always" : "min2";
  const words = new Intl.NumberFormat(pluralLocale ?? dateLocale, { ...options, useGrouping: useGrouping as boolean }); // This TypeScript library knows only the booleans.
  const sample = new Intl.NumberFormat(numberLocale, { useGrouping: true }).formatToParts(11111.1);
  const separator = new Map(sample.filter((p) => p.type === "group" || p.type === "decimal").map((p) => [p.type, p.value]));
  return (value) => words.formatToParts(value).map((p) => separator.get(p.type) ?? p.value).join("");
}

/** An amount of minutes, hours or days in the reader's own words and digits ("1.5 hours"). */
export function localeDuration(value: number, unit: "minute" | "hour" | "day"): string {
  try {
    return wordFormatter({ style: "unit", unit, unitDisplay: "long" })(value);
  } catch {
    return `${localeNumber(value)} ${unit}`;
  }
}

/** A short month and day in the selected zone and calendar order, for an axis with one row a day. */
export function localeMonthDay(ts: number): string {
  const date = new Date(ts);
  return Number.isNaN(date.getTime()) ? "" : formatDate(date, true);
}

/** An instant's wall clock in the selected zone, written as if that clock were UTC. */
function wallClock(formatter: Intl.DateTimeFormat, at: number): number {
  const parts = new Map(formatter.formatToParts(at).map((p) => [p.type, Number(p.value)]));
  return Date.UTC(parts.get("year")!, parts.get("month")! - 1, parts.get("day")!, parts.get("hour"), parts.get("minute"), parts.get("second"));
}

/** An instant as a spreadsheet sorts it, "YYYY-MM-DD HH:MM" in the selected zone; "" when it is not one. */
export function sortableDateTime(iso: string | number | Date): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const clock = new Intl.DateTimeFormat("en-US", {
    year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric", second: "numeric", hourCycle: "h23", timeZone,
  });
  return new Date(wallClock(clock, date.getTime())).toISOString().slice(0, 16).replace("T", " ");
}

/** Each midnight in the selected zone, from the one that begins `start`'s day to the last before `end`. */
export function localeDayStarts(start: number, end: number, max: number): number[] {
  if (!Number.isFinite(start) || !Number.isFinite(end)) return [];
  const clock = new Intl.DateTimeFormat("en-US", {
    year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric", second: "numeric", hourCycle: "h23", timeZone,
  });
  const DAY = 86_400_000;
  const out: number[] = [];
  for (let day = Math.floor(wallClock(clock, start) / DAY) * DAY; out.length < max; day += DAY) {
    // The zone's offset at a first guess, then at the corrected instant, settles a day the clock changes on.
    const guess = day - (wallClock(clock, day) - day);
    const midnight = day - (wallClock(clock, guess) - guess);
    if (midnight >= end) break;
    out.push(midnight);
  }
  return out;
}

const ENGLISH_COUNTS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];

/**
 * A count of things in running text: zero to nine spelled out in English ("Logged one error"), as the
 * Guide writes them; any other count, and every count in another language, in the locale's digits.
 */
export function localeCount(value: number): string {
  const english = (pluralLocale ?? "en").toLowerCase().startsWith("en");
  return english && Number.isInteger(value) && value >= 0 && value < ENGLISH_COUNTS.length
    ? ENGLISH_COUNTS[value] : localeNumber(value);
}

/** A file size in the locale's own digits and unit, matching the backend's 1024-byte KB. */
export function localeFileSize(bytes: number): string {
  const kilo = bytes >= 1024;
  return wordFormatter({
    style: "unit", unit: kilo ? "kilobyte" : "byte", unitDisplay: "short",
    maximumFractionDigits: kilo ? 1 : 0,
  })(kilo ? bytes / 1024 : bytes);
}

/**
 * Fold case and accents for matching typed search words against display text.
 *
 * Only the combining diacritics of Latin, Greek and Cyrillic are dropped, so
 * "ubersicht" finds "Übersicht" while Japanese voicing marks and Hangul, which
 * decompose too, recompose unchanged.
 */
export function foldForSearch(text: string): string {
  return text.normalize("NFKC").toLocaleLowerCase(dateLocale)
    .normalize("NFD").replace(/[\u0300-\u036f]/g, "").normalize("NFC");
}

/** CLDR plural category for a count in the active panel language. */
export function localePluralCategory(value: number): Intl.LDMLPluralRule {
  if (pluralRules === null) pluralRules = new Intl.PluralRules(pluralLocale);
  return pluralRules.select(value);
}

/**
 * A large count in the locale's own short form: 48.2K, 4.8万, 1,2 Mio.
 *
 * Delegates to CLDR rather than appending a localized suffix to an
 * English-scaled figure: Chinese groups by 10^4 (万), so translating the suffix
 * cannot produce the right NUMBER. Some locales decline to abbreviate thousands
 * (German renders 48.200), so the result can be wider than the English form.
 *
 * Zero, negative and non-finite values collapse to "0" so a missing usage
 * counter reads as nothing rather than as NaN.
 */
export function localeCompactNumber(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return "0";
  compactFormatter ??= wordFormatter({ notation: "compact", maximumFractionDigits: 1 });
  return compactFormatter(value);
}

/**
 * Compare two display strings for sorting, in the panel's language.
 *
 * A bare a.localeCompare(b) sorts by the BROWSER's language, so a panel in one
 * language would order its lists by another's rules wherever alphabet or
 * accent handling differs. Collation options stay at their defaults: numeric
 * collation would reorder lists ("Light 10" sorts before "Light 2" today),
 * which is a separate decision from localizing them.
 */
export function compareStrings(a: string, b: string): number {
  if (collator === null) collator = new Intl.Collator(dateLocale);
  return collator.compare(a, b);
}
