export const usd = (v: number | null | undefined, digits = 0): string =>
  v == null ? "–" : (v < 0 ? "-$" : "$") +
    Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

export const pct = (v: number | null | undefined, digits = 1): string =>
  v == null ? "–" : (v > 0 ? "+" : "") + v.toFixed(digits) + "%";

export const num = (v: number | null | undefined, digits = 2): string =>
  v == null ? "–" : Number(v).toLocaleString("en-US", { maximumFractionDigits: digits });

export const tone = (v: number | null | undefined): string => (v == null ? "" : v >= 0 ? "good" : "bad");

export const utc = (iso: string | null): string => (iso ?? "").replace("T", " ").slice(0, 16);
