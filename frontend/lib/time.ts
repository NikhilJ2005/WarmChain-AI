/** "just now", "5 min ago", "3 h ago", else a local date-time. */
export function timeAgo(iso: string, now: number = Date.now()): string {
  const s = Math.round((now - new Date(iso).getTime()) / 1000);
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86_400) return `${Math.round(s / 3600)} h ago`;
  return new Date(iso).toLocaleString();
}

export const localTime = (iso: string) => new Date(iso).toLocaleString();
