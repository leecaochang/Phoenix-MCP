/**
 * How long a Health finding has lasted, or how long until it happens, in the reader's words:
 * minutes under an hour (at least one), hours under a day, then whole days. Never "0 days".
 */

import { tn } from "../i18n";
import { localeCount } from "../i18n/format";

export function healthDuration(hours: number): string {
  if (hours < 1) {
    const minutes = Math.max(1, Math.floor(hours * 60));
    return tn("health.durationMinutes", minutes, { count: localeCount(minutes) });
  }
  if (hours < 24) {
    const whole = Math.floor(hours);
    return tn("health.durationHours", whole, { count: localeCount(whole) });
  }
  const days = Math.floor(hours / 24);
  return tn("health.durationDays", days, { count: localeCount(days) });
}
