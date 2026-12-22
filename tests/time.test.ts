import { describe, expect, it } from 'vitest';
import { vanClock24, vanDayKey, vanHour, vanOffsetMin, vanTime, vanZone } from '../shared/time.ts';

/**
 * The clock is pinned here on purpose. It is not derived from the platform's timezone database,
 * because the platforms disagree -- Chrome 159 and node 22 say UTC-7 for December 2026, node 24
 * says UTC-8 -- and a city that shows a different hour depending on which runtime drew it is
 * worse than one that is simply wrong. If British Columbia changes its mind, this file is the
 * argument to update, and these expectations are the record of what was believed and when.
 */
describe('Vancouver time', () => {
  const Z = (s: string) => Date.parse(s);

  it('changed its clocks until March 2026', () => {
    expect(vanOffsetMin(Z('2025-01-15T20:00:00Z'))).toBe(-480);   // PST
    expect(vanOffsetMin(Z('2025-06-15T20:00:00Z'))).toBe(-420);   // PDT
    expect(vanOffsetMin(Z('2025-11-02T09:00:00Z'))).toBe(-480);   // back to PST
    expect(vanOffsetMin(Z('2026-03-08T09:59:00Z'))).toBe(-480);
  });

  it('stays on UTC-7 from the last transition onwards', () => {
    expect(vanOffsetMin(Z('2026-03-08T10:00:00Z'))).toBe(-420);
    // the fall-back that the old rule would have applied, and which does not happen
    expect(vanOffsetMin(Z('2026-11-02T09:00:00Z'))).toBe(-420);
    expect(vanOffsetMin(Z('2026-12-19T22:00:00Z'))).toBe(-420);
    expect(vanOffsetMin(Z('2027-07-04T12:00:00Z'))).toBe(-420);
  });

  it('puts the parade where the measurements put it', () => {
    // The clip of the procession at Marinaside: a Pixel filename, which is UTC, from a phone
    // whose clock agreed with TransLink's feed to under a minute. Matt, who was standing at the
    // window, puts it at 14:32.
    expect(vanClock24(Z('2026-12-19T21:31:19Z'))).toBe('14:31');
    expect(vanDayKey(Z('2026-12-19T21:31:19Z'))).toBe('2026-12-19');
    // and the window the model covers
    expect(vanTime(2026, 11, 19, 14, 0)).toBe(Z('2026-12-19T21:00:00Z'));
    expect(vanTime(2026, 11, 19, 17, 30)).toBe(Z('2026-12-20T00:30:00Z'));
  });

  it('round-trips a wall clock through an epoch', () => {
    for (const [h, mi] of [[0, 0], [9, 15], [13, 30], [17, 30], [23, 59]] as const) {
      expect(vanClock24(vanTime(2026, 11, 19, h, mi))).toBe(`${String(h).padStart(2, '0')}:${String(mi).padStart(2, '0')}`);
    }
  });

  it('gives the sun the right hour', () => {
    expect(vanHour(Z('2026-12-19T21:00:00Z'))).toBeCloseTo(14, 6);
    expect(vanHour(Z('2026-12-19T20:30:00Z'))).toBeCloseTo(13.5, 6);
  });

  it('labels the zone in a vocabulary nobody can misread', () => {
    expect(vanZone(Z('2026-12-19T21:00:00Z'))).toBe('UTC−7');
    expect(vanZone(Z('2025-12-19T21:00:00Z'))).toBe('UTC−8');
  });
});
