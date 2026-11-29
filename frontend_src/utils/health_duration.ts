/**
 * How long a Health finding has lasted, or how long until it happens, in the reader's words:
 * minutes under an hour (at least one), hours under 72, then whole days. Never "0 days", and never
 * "239 hours". The models reading a finding get the same words (duration_words in health/findings.py).
 */

import { tn } from "../i18n";
import { localeCount } from "../i18n/format";

/** Below this many hours a duration reads in hours. */
export const DAYS_FROM_HOURS = 72;

export function healthDuration(hours: number): string {
  if (hours < 1) {
    const minutes = Math.max(1, Math.floor(hours * 60));
    return tn("health.durationMinutes", minutes, { count: localeCount(minutes) });
  }
  if (hours < DAYS_FROM_HOURS) {
    const whole = Math.floor(hours);
    return tn("health.durationHours", whole, { count: localeCount(whole) });
  }
  const days = Math.floor(hours / 24);
  return tn("health.durationDays", days, { count: localeCount(days) });
}
