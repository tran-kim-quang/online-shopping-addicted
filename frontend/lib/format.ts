import type { AppLocale } from "@/i18n/routing";

/** Compose crawled text for display, including values stored before ingest normalization. */
export function toNfc(value: string | null | undefined): string {
  return (value ?? "").normalize("NFC");
}

const EMPTY_VALUE = "—";

function toIntlLocale(locale: AppLocale | string): string {
  return locale.startsWith("en") ? "en-US" : "vi-VN";
}

function isFiniteNumber(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

export function formatCurrencyVnd(
  value: number | null | undefined,
  locale: AppLocale | string
): string {
  if (!isFiniteNumber(value)) return EMPTY_VALUE;
  return new Intl.NumberFormat(toIntlLocale(locale), {
    style: "currency",
    currency: "VND",
    maximumFractionDigits: 0,
  }).format(value);
}

export function formatCurrencyUsd(
  value: number | null | undefined,
  locale: AppLocale | string
): string {
  if (!isFiniteNumber(value)) return EMPTY_VALUE;
  return new Intl.NumberFormat(toIntlLocale(locale), {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  }).format(value);
}

export function formatNumber(
  value: number | null | undefined,
  locale: AppLocale | string,
  options?: Intl.NumberFormatOptions
): string {
  if (!isFiniteNumber(value)) return EMPTY_VALUE;
  return new Intl.NumberFormat(toIntlLocale(locale), options).format(value);
}

export function formatCompactNumber(
  value: number | null | undefined,
  locale: AppLocale | string
): string {
  if (!isFiniteNumber(value)) return EMPTY_VALUE;
  return new Intl.NumberFormat(toIntlLocale(locale), {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);
}

/**
 * Formats a 0..100 percentage value (e.g. `66.7` -> `66,7%` in vi, `66.7%` in en).
 */
export function formatPercent(
  value: number | null | undefined,
  locale: AppLocale | string,
  fractionDigits = 1
): string {
  if (!isFiniteNumber(value)) return EMPTY_VALUE;
  return new Intl.NumberFormat(toIntlLocale(locale), {
    style: "percent",
    minimumFractionDigits: 0,
    maximumFractionDigits: fractionDigits,
  }).format(value / 100);
}

export function formatRating(
  value: number | null | undefined,
  locale: AppLocale | string
): string {
  if (!isFiniteNumber(value)) return EMPTY_VALUE;
  return new Intl.NumberFormat(toIntlLocale(locale), {
    minimumFractionDigits: 1,
    maximumFractionDigits: 2,
  }).format(value);
}

function parseDate(value: string | Date | null | undefined): Date | null {
  if (!value) return null;
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

function extractDateParts(
  date: Date,
  locale: string,
  options: Intl.DateTimeFormatOptions
): Record<string, string> {
  const parts = new Intl.DateTimeFormat(locale, options).formatToParts(date);
  const map: Record<string, string> = {};
  for (const part of parts) {
    if (part.type !== "literal") {
      map[part.type] = part.value;
    }
  }
  return map;
}

export function formatDateTime(
  value: string | Date | null | undefined,
  locale: AppLocale | string
): string {
  const date = parseDate(value);
  if (!date) return EMPTY_VALUE;
  if (locale.startsWith("en")) {
    return new Intl.DateTimeFormat("en-US", {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    })
      .format(date)
      .replace(/\u202f/g, " ");
  }
  const parts = extractDateParts(date, "vi-VN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  return `${parts.day}/${parts.month}/${parts.year} ${parts.hour}:${parts.minute}`;
}

export function formatDate(
  value: string | Date | null | undefined,
  locale: AppLocale | string
): string {
  const date = parseDate(value);
  if (!date) return EMPTY_VALUE;
  if (locale.startsWith("en")) {
    return new Intl.DateTimeFormat("en-US", {
      year: "numeric",
      month: "short",
      day: "numeric",
    }).format(date);
  }
  const parts = extractDateParts(date, "vi-VN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  return `${parts.day}/${parts.month}/${parts.year}`;
}

export function formatShortDateTime(
  value: string | Date | null | undefined,
  locale: AppLocale | string
): string {
  const date = parseDate(value);
  if (!date) return EMPTY_VALUE;
  if (locale.startsWith("en")) {
    return new Intl.DateTimeFormat("en-US", {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    })
      .format(date)
      .replace(/\u202f/g, " ");
  }
  const parts = extractDateParts(date, "vi-VN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  return `${parts.day}/${parts.month} ${parts.hour}:${parts.minute}`;
}

export function formatRelativeTime(
  value: string | Date | null | undefined,
  locale: AppLocale | string,
  now: Date = new Date()
): string {
  const date = parseDate(value);
  if (!date) return EMPTY_VALUE;

  const diffSeconds = Math.round((date.getTime() - now.getTime()) / 1000);
  const absSeconds = Math.abs(diffSeconds);
  const rtf = new Intl.RelativeTimeFormat(toIntlLocale(locale), {
    numeric: "auto",
  });

  if (absSeconds < 60) {
    return rtf.format(diffSeconds, "second");
  }
  const diffMinutes = Math.round(diffSeconds / 60);
  if (Math.abs(diffMinutes) < 60) {
    return rtf.format(diffMinutes, "minute");
  }
  const diffHours = Math.round(diffSeconds / 3600);
  if (Math.abs(diffHours) < 24) {
    return rtf.format(diffHours, "hour");
  }
  const diffDays = Math.round(diffSeconds / 86400);
  if (Math.abs(diffDays) < 30) {
    return rtf.format(diffDays, "day");
  }
  const diffMonths = Math.round(diffDays / 30);
  if (Math.abs(diffMonths) < 12) {
    return rtf.format(diffMonths, "month");
  }
  return rtf.format(Math.round(diffDays / 365), "year");
}

export function formatElapsedTimer(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}
