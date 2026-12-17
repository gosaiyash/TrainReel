/** One row of manifest.jsonl, as served by GET /api/clips. */
export interface Clip {
  id: string;
  caption: string;
  license: string;
  status: 'keep' | 'drop';
  reasons: string[];
  needs_review: boolean;
  review: 'accepted' | 'rejected' | null;
  caption_edited?: boolean;
  caption_source?: 'vlm' | 'file';
  text_overlay?: number | null;
  sideways?: number | null;
  caption_hint?: string;
  author?: string;
  source?: string;
  sharpness: number;
  motion: number;
  brightness: number;
  aesthetic: number | null;
  align: number | null;
  duration: number;
}

export type Decision = Clip['review'];

/** What the card badge says: a human decision wins over the filter result. */
export function stateOf(c: Clip): { key: string; label: string } {
  if (c.review === 'accepted') return { key: 'accepted', label: c.status === 'drop' ? 'Accepted (override)' : 'Accepted' };
  if (c.review === 'rejected') return { key: 'rejected', label: 'Rejected' };
  return c.status === 'keep' ? { key: 'keep', label: 'Kept' } : { key: 'drop', label: 'Dropped' };
}

/** "video_s000_01" -> ["video", "_s000_01"], so the piece number stays visible when the name is cut. */
export function splitId(id: string): [string, string] {
  const m = id.match(/^(.*?)(_s\d+(?:_\d+)?)$/);
  return m ? [m[1], m[2]] : [id, ''];
}

/** 0..100 for a meter bar. Aesthetic is ~1..10; CLIP caption match lives in ~0.15..0.35. */
export function meter(value: number | null, lo: number, hi: number): number {
  if (value == null) return 0;
  return Math.round(Math.min(100, Math.max(0, ((value - lo) / (hi - lo)) * 100)));
}

export const reasonLabel = (r: string) => r.replaceAll('_', ' ');
