/**
 * Vancouver's clock, stated rather than looked up.
 *
 * British Columbia stopped changing its clocks. The last transition in the timezone database is
 * **2026-03-08 10:00Z**, forward to UTC-7, and there is no transition after it through 2028:
 * the fall-back that would have happened on 2 November 2026 does not. The province is on
 * permanent daylight time, legislated years ago and finally in effect, and tzdata labels the
 * result `MST` because that is the zone with that offset and no summer rule.
 *
 * This is written out rather than asked of the platform because the platforms disagree. Chrome
 * 159, node 22 and this machine's own tzdata all answer -7 for December 2026; node 24, with
 * older data bundled into its ICU, answers -8. Code that formats a time differently depending
 * on which runtime it happens to be in is worse than code that is simply wrong, because only
 * one of those gets noticed.
 *
 * A caution for anyone reading this after a `git log`: an earlier version of this file, and the
 * notes around it, argued for -8 on the strength of a measurement that had been misread. The
 * experiment compared the parade capture against the server's recording and found a one-hour
 * offset -- but the file being compared had already had an hour added to it, so the measurement
 * was cancelling that out and the true offset was zero. Re-run against the raw capture it is
 * zero: median 0 m over 1,001 buses. The capture's clock was always right, and so was -7.
 */
const PST = -480, PDT = -420;
/** 2026-03-08 10:00Z: the last time the clocks moved here. After it, -7 and no further change. */
const LAST_CHANGE = Date.UTC(2026, 2, 8, 10, 0, 0);

/** The date of the nth Sunday of a month, in UTC. */
function nthSunday(year: number, month: number, n: number): number {
  const first = Date.UTC(year, month, 1);
  const dow = new Date(first).getUTCDay();
  return Date.UTC(year, month, 1 + ((7 - dow) % 7) + (n - 1) * 7);
}

/** Vancouver's offset from UTC in minutes. Negative, unlike Date.getTimezoneOffset. */
export function vanOffsetMin(t: number): number {
  if (t >= LAST_CHANGE) return PDT;                 // permanent, from March 2026
  const y = new Date(t).getUTCFullYear();
  const start = nthSunday(y, 2, 2) + 10 * 3600e3;   // 02:00 PST is 10:00 UTC
  const end = nthSunday(y, 10, 1) + 9 * 3600e3;     // 02:00 PDT is 09:00 UTC
  return t >= start && t < end ? PDT : PST;
}

/**
 * What to print beside a time so it cannot be misread. The offset, not a three-letter name:
 * this zone is `PDT` to the people in it, `MST` to the timezone database, and neither reading
 * helps somebody looking at a December afternoon. `UTC-7` is true in every vocabulary.
 */
export const vanZone = (t: number) => `UTC${vanOffsetMin(t) / 60 >= 0 ? '+' : '−'}${Math.abs(vanOffsetMin(t) / 60)}`;

export interface VanParts { y: number; mo: number; day: number; dow: number; h: number; mi: number; s: number }
/** The wall clock in Vancouver, as numbers. Shifting into UTC and reading UTC fields is the
 *  whole trick: no formatter is consulted, so none can disagree. */
export function vanParts(t: number): VanParts {
  const d = new Date(t + vanOffsetMin(t) * 60000);
  return { y: d.getUTCFullYear(), mo: d.getUTCMonth(), day: d.getUTCDate(), dow: d.getUTCDay(), h: d.getUTCHours(), mi: d.getUTCMinutes(), s: d.getUTCSeconds() };
}

/** Epoch ms for a Vancouver wall clock. The offset is resolved from the guess and then checked,
 *  because within an hour of a clock change the first answer can be the wrong one. */
export function vanTime(y: number, mo: number, day: number, h = 0, mi = 0, s = 0): number {
  const guess = Date.UTC(y, mo, day, h, mi, s);
  return guess - vanOffsetMin(guess - vanOffsetMin(guess) * 60000) * 60000;
}

const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const MONL = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const DAY = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const DAYL = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const p2 = (n: number) => String(n).padStart(2, '0');

/** A GTFS service day here: `20261219`, Monday = 0, and seconds since local midnight. Four
 *  files computed this with their own copy of an Intl formatter, which meant the schedule
 *  resolved an hour differently on node 22 and node 24 — the deployed server and this laptop. */
export function vanServiceDay(t: number): { ymd: string; dow: number; sec: number } {
  const v = vanParts(t);
  return { ymd: `${v.y}${p2(v.mo + 1)}${p2(v.day)}`, dow: (v.dow + 6) % 7, sec: v.h * 3600 + v.mi * 60 + v.s };
}

/** 2:32 PM */
export const vanClock = (t: number) => { const v = vanParts(t); return `${v.h % 12 || 12}:${p2(v.mi)} ${v.h < 12 ? 'AM' : 'PM'}`; };
/** 14:32 */
export const vanClock24 = (t: number) => { const v = vanParts(t); return `${p2(v.h)}:${p2(v.mi)}`; };
/** Sat, Dec 19 */
export const vanDay = (t: number) => { const v = vanParts(t); return `${DAY[v.dow]}, ${MON[v.mo]} ${v.day}`; };
/** Saturday, December 19 */
export const vanDayLong = (t: number) => { const v = vanParts(t); return `${DAYL[v.dow]}, ${MONL[v.mo]} ${v.day}`; };
/** 2026-12-19, for asking whether two instants are the same day here */
export const vanDayKey = (t: number) => { const v = vanParts(t); return `${v.y}-${p2(v.mo + 1)}-${p2(v.day)}`; };
/** Hours since Vancouver midnight, fractional. This drives the sun, so an hour wrong here is an
 *  hour of daylight wrong rather than a mislabelled caption. */
export const vanHour = (t: number) => { const v = vanParts(t); return v.h + v.mi / 60 + v.s / 3600; };
