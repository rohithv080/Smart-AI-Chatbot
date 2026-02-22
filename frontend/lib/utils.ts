/**
 * lib/utils.ts — Utility helpers
 */
import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function truncate(str: string, max: number): string {
  return str.length > max ? str.slice(0, max) + "…" : str;
}

/** Poll a callback every `ms` milliseconds until `predicate` returns true or timeout. */
export async function pollUntil(
  callback: () => Promise<boolean>,
  ms = 2000,
  timeoutMs = 120_000,
): Promise<boolean> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (await callback()) return true;
    await new Promise((r) => setTimeout(r, ms));
  }
  return false;
}
