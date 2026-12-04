// Formatting helpers. Times show in BST (UTC+6) with the label "BST" (DESIGN.md §6).

const BST_OFFSET_MIN = 6 * 60;

export const int = (n: number) => n.toLocaleString("en-US");

/** 0.142 → "14.2%"; small rates keep two decimals ("0.07%") */
export function pct(rate: number, digits?: number): string {
  const p = rate * 100;
  const d = digits ?? (p !== 0 && Math.abs(p) < 1 ? 2 : 1);
  return `${p.toFixed(d)}%`;
}

/** already a percentage number: 1.64 → "1.64%" */
export const pctNum = (p: number, digits = 2) => `${p.toFixed(digits)}%`;

/** Error-budget percentages arrive rounded to 2 decimals (SCHEMA budget.*_pct): never show more digits than that.
 *  A non-zero amount that rounds to 0.00 shows "<0.01%" (used) or ">99.99%" (remaining), not a false 0 or 100. */
export function budgetPct(p: number | null | undefined, { used = 0, remaining = false } = {}): string {
  if (p === null || p === undefined || Number.isNaN(p)) return "—"; // pipeline still running
  if (remaining) return p >= 100 && used > 0 ? ">99.99%" : pctNum(p);
  return p < 0.01 && (p > 0 || used > 0) ? "<0.01%" : pctNum(p);
}

/** 142 → "142×", 0.7 → "0.7×" */
export function burn(x: number): string {
  const d = x >= 100 ? 0 : 1;
  return `${Number(x.toFixed(d)).toString()}×`;
}

function toBst(iso: string): Date {
  const t = new Date(iso).getTime();
  return new Date(t + BST_OFFSET_MIN * 60_000);
}

const pad = (n: number) => String(n).padStart(2, "0");

/** "02:05 BST" */
export function timeBst(iso: string): string {
  const d = toBst(iso);
  return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} BST`;
}

/** "3 Dec 02:05 BST" */
export function dateTimeBst(iso: string): string {
  const d = toBst(iso);
  const mon = d.toLocaleString("en-US", { month: "short", timeZone: "UTC" });
  return `${d.getUTCDate()} ${mon} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} BST`;
}

/** minutes → "10 min", "2 h 5 min", "3 d" */
export function duration(min: number): string {
  if (min < 60) return `${Math.round(min)} min`;
  if (min < 24 * 60) {
    const h = Math.floor(min / 60);
    const m = Math.round(min % 60);
    return m ? `${h} h ${m} min` : `${h} h`;
  }
  return `${Math.round(min / (24 * 60))} d`;
}

/** age of an ISO time relative to now; older than a day shows the date instead */
export function age(iso: string, now: number): string {
  const min = (now - new Date(iso).getTime()) / 60_000;
  if (min < 0) return "just now";
  return min < 24 * 60 ? duration(min) : dateTimeBst(iso);
}

/** "farhana.akter@kolapata.example" → "farhana.akter" */
export const shortAuthor = (a: string | null | undefined) => (a ? a.split("@")[0] : "unknown");

export function hhmm(ms: number): string {
  const d = new Date(ms);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
