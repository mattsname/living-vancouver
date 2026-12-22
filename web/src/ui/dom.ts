import { vanClock, vanDay, vanDayKey, vanHour } from '../../../shared/time.ts';
/** Tiny hyperscript. All text goes through textContent, so feed data can never become markup. */
type Kid = Node | string | number | null | undefined | false;
export function h<K extends keyof HTMLElementTagNameMap>(tag: K, props: Record<string, any> = {}, ...kids: (Kid | Kid[])[]): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag); for (const [k, v] of Object.entries(props)) { if (v == null || v === false) continue; if (k.startsWith('on')) e.addEventListener(k.slice(2).toLowerCase(), v); else if (k === 'class') e.className = v; else if (k === 'style') e.style.cssText = v; else if (k in e && k !== 'list') (e as any)[k] = v; else e.setAttribute(k, v === true ? '' : String(v)); }
  for (const c of kids.flat()) if (c != null && c !== false) e.append(c instanceof Node ? c : String(c)); return e;
}
export function svg(path: string, size = 18, extra = ''): SVGSVGElement { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('width', String(size)); s.setAttribute('height', String(size)); s.setAttribute('aria-hidden', 'true'); if (extra) s.setAttribute('class', extra); const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('d', path); s.append(p); return s; }
// Every clock on this page comes from shared/time.ts and none of them asks the browser what
// America/Vancouver means, because the browsers do not agree: Chrome 159 and node 22 say UTC-7
// for December 2026, node 24 says UTC-8. The rule is written down there instead, with the
// evidence. `zone` is for putting beside a time so a reader never has to guess which clock.
export { vanZone as zone } from '../../../shared/time.ts';
export const fTime = vanClock;
export const fDay = vanDay;
export const dayKey = vanDayKey;
export const fWhen = (t: number, now = Date.now()) => (dayKey(t) === dayKey(now) ? fTime(t) : `${fDay(t)}, ${fTime(t)}`);
export function ago(ms: number): string { const s = Math.max(0, Math.round(ms / 1000)); return s < 60 ? `${s}s` : s < 5400 ? `${Math.round(s / 60)} min` : s < 129600 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} d`; }
/** Hours since Vancouver midnight. This one drives the sun, not a caption. */
export const hourIn = vanHour;
export const safeUrl = (u: unknown) => (typeof u === 'string' && /^https?:\/\//i.test(u) ? u : undefined);
