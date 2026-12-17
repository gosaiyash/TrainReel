/**
 * Plain-language names, grades and explanations for everything the pipeline measures,
 * so the app reads for someone who has never seen the code.
 */
import { Clip } from './clip';

export type Tone = 'good' | 'ok' | 'bad' | 'none';
export interface Grade { label: string; tone: Tone; }

/** Quality rule thresholds (same names and defaults as vde/pipeline.py DEFAULTS). */
export interface Thresholds {
  min_sharpness: number; min_motion: number; max_motion: number; min_brightness: number; max_brightness: number;
  min_aesthetic: number; min_align: number; dup_threshold: number; max_sideways: number; max_text_overlay: number;
}
export const DEFAULT_THRESHOLDS: Thresholds = {
  min_sharpness: 30, min_motion: 0.002, max_motion: 0.25, min_brightness: 0.08, max_brightness: 0.95,
  min_aesthetic: 4.5, min_align: 0.2, dup_threshold: 0.95, max_sideways: 0.35, max_text_overlay: 0.003,
};

export const SCORES = {
  aesthetic: { name: 'Visual quality', help: 'How good the frames look (light, composition, detail), judged by an AI image model on a 0-10 scale.' },
  align: { name: 'Caption accuracy', help: 'How well the caption describes what is on screen, checked by an AI image model.' },
  sharpness: { name: 'Sharpness', help: 'How crisp the picture is. Blurry clips teach a model to make blurry video.' },
  motion: { name: 'Movement', help: 'How much changes between frames. Too little looks like a still photo; too much is shaky.' },
  brightness: { name: 'Lighting', help: 'Average brightness. Very dark or washed-out clips are filtered out.' },
  text_overlay: { name: 'Text on screen', help: 'Subtitles, titles, logos or dates burned into the video. A model would learn to draw them.' },
  sideways: { name: 'Orientation', help: 'Whether the video looks turned on its side, which would teach a model wrong directions.' },
} as const;

const g = (label: string, tone: Tone): Grade => ({ label, tone });
const t = (th: Partial<Thresholds> | undefined): Thresholds => ({ ...DEFAULT_THRESHOLDS, ...(th ?? {}) });

export function gradeQuality(v: number | null, th?: Partial<Thresholds>): Grade {
  if (v == null) return g('Not checked', 'none');
  const min = t(th).min_aesthetic;
  return v >= min + 1 ? g('Great', 'good') : v >= min ? g('Good', 'good') : g('Low', 'bad');
}

export function gradeAccuracy(c: Pick<Clip, 'align' | 'needs_review'>): Grade {
  if (c.align == null) return g('Not checked', 'none');
  if (c.needs_review) return g('Check it', 'bad');
  return c.align >= 0.25 ? g('Good', 'good') : g('Fair', 'ok');
}

export function gradeSharpness(v: number, th?: Partial<Thresholds>): Grade {
  const min = t(th).min_sharpness;
  return v < min ? g('Blurry', 'bad') : v < min * 3 ? g('Soft', 'ok') : g('Sharp', 'good');
}

export function gradeMovement(v: number, th?: Partial<Thresholds>): Grade {
  const x = t(th);
  if (v < x.min_motion) return g('Barely moves', 'bad');
  if (v > x.max_motion) return g('Too shaky', 'bad');
  return v < 0.01 ? g('Calm', 'good') : g('Lively', 'good');
}

export function gradeLighting(v: number, th?: Partial<Thresholds>): Grade {
  const x = t(th);
  return v < x.min_brightness ? g('Too dark', 'bad') : v > x.max_brightness ? g('Too bright', 'bad') : g('Good', 'good');
}

export function gradeText(v: number | null | undefined, th?: Partial<Thresholds>): Grade {
  if (v == null) return g('Not checked', 'none');
  return v > t(th).max_text_overlay ? g(`Yes, ${(v * 100).toFixed(1)}% of the picture`, 'bad') : g('None', 'good');
}

export function gradeOrientation(v: number | null | undefined, th?: Partial<Thresholds>): Grade {
  if (v == null) return g('Not checked', 'none');
  return v > t(th).max_sideways ? g('Turned sideways', 'bad') : g('Upright', 'good');
}

/** 0..100 position for a score bar. */
export function barPct(v: number | null | undefined, lo: number, hi: number): number {
  if (v == null) return 0;
  return Math.round(Math.min(100, Math.max(0, ((v - lo) / (hi - lo)) * 100)));
}

export const REASONS: Record<string, string> = {
  blurry: 'Blurry',
  static: 'Barely moves',
  too_much_motion: 'Too shaky or fast',
  bad_exposure: 'Too dark or too bright',
  low_aesthetic: 'Low visual quality',
  duplicate: 'Same as another clip',
  sideways: 'Turned sideways',
  burned_in_text: 'Text on screen',
};
export const reasonName = (r: string) => REASONS[r] ?? r.replaceAll('_', ' ');

/** What a clip's status means for the user. A human decision wins over the automatic result. */
export function statusOf(c: Pick<Clip, 'status' | 'review'>): { key: string; label: string; help: string } {
  if (c.review === 'accepted')
    return { key: 'accepted', label: 'Approved', help: c.status === 'drop' ? 'You approved it although it was filtered out.' : 'You approved it.' };
  if (c.review === 'rejected') return { key: 'rejected', label: 'Rejected', help: 'You rejected it: it will not be exported.' };
  return c.status === 'keep'
    ? { key: 'keep', label: 'Ready', help: 'Passed every quality check.' }
    : { key: 'drop', label: 'Filtered out', help: 'Failed a quality check. You can still approve it.' };
}

export const VIEW_NAMES: Record<string, string> = {
  flagged: 'Needs check', keep: 'Ready', dropped: 'Filtered out', all: 'All',
};

export function licenseName(id: string | null | undefined): string {
  if (!id) return 'No license';
  if (id === 'OWNED') return 'Your own footage';
  if (id === 'CC0-1.0') return 'Free to use (CC0)';
  if (id === 'PDM') return 'Public domain';
  const m = id.match(/^CC-(BY(?:-SA)?)-([\d.]+)$/);
  if (m) return m[1] === 'BY' ? `Free with credit (CC BY ${m[2]})` : `Free with credit, share alike (CC BY-SA ${m[2]})`;
  return id;
}

/** Friendly names for Wikimedia Commons categories we know work well. */
export const COMMONS_TOPICS: { category: string; name: string }[] = [
  { category: 'Videos of waterfalls', name: 'Waterfalls' },
  { category: 'Videos of rivers', name: 'Rivers' },
  { category: 'Videos of the sea', name: 'Sea and waves' },
  { category: 'Aerial videos', name: 'Aerial and drone' },
  { category: 'Videos of dogs', name: 'Dogs' },
  { category: 'Videos of cats', name: 'Cats' },
];

export const TASK_NAMES: Record<string, string> = {
  preview_commons: 'Checking Wikimedia Commons',
  fetch: 'Downloading videos',
  process: 'Processing footage',
  caption: 'Writing captions',
  rescore: 'Updating quality checks',
  export: 'Exporting the dataset',
  bench: 'Speed test',
  shoteval: 'Scene-cut accuracy test',
};

/** Why Wikimedia Commons files were skipped, in plain words. */
export const SKIP_REASONS: Record<string, string> = {
  not_video: 'Not a video',
  no_file: 'No file',
  license_unknown: 'License not allowed',
  duration: 'Shorter than 3 s or longer than 5 min',
  too_big: 'File larger than 200 MB',
  low_resolution: 'Lower than 480p',
  over_budget: 'Over your limits',
};

/** Licenses a user can give their own footage. */
export const OWN_LICENSES = [
  { id: 'OWNED', name: 'My own footage (I filmed it or own all rights)' },
  { id: 'CC0-1.0', name: 'CC0 (no rights reserved)' },
  { id: 'CC-BY-4.0', name: 'CC BY 4.0 (credit the author)' },
  { id: 'CC-BY-SA-4.0', name: 'CC BY-SA 4.0 (credit, share alike)' },
  { id: 'PDM', name: 'Public domain' },
];

/** Short license name for tables ("CC BY-SA 4.0"); licenseName() gives the plain meaning for tooltips. */
export function licenseShort(id: string | null | undefined): string {
  if (!id) return 'None';
  if (id === 'OWNED') return 'Yours';
  if (id === 'PDM') return 'Public domain';
  return id.replace(/^CC-BY-SA-/, 'CC BY-SA ').replace(/^CC-BY-/, 'CC BY ').replace('CC0-1.0', 'CC0');
}
