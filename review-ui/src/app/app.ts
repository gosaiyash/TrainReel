import { HttpClient } from '@angular/common/http';
import { Component, computed, inject, linkedSignal, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';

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
  sharpness: number;
  motion: number;
  brightness: number;
  aesthetic: number | null;
  align: number | null;
  duration: number;
}

export type View = 'flagged' | 'keep' | 'dropped' | 'all';
export const VIEWS: View[] = ['flagged', 'keep', 'dropped', 'all'];

const IN_VIEW: Record<View, (c: Clip) => boolean> = {
  flagged: (c) => c.status === 'keep' && c.needs_review,
  keep: (c) => c.status === 'keep',
  dropped: (c) => c.status === 'drop',
  all: () => true,
};

@Component({
  selector: 'app-root',
  imports: [DecimalPipe],
  templateUrl: './app.html',
  styleUrl: './app.css',
  host: { '(document:keydown)': 'onKey($event)' },
})
export class App {
  private readonly http = inject(HttpClient);
  readonly views = VIEWS;

  readonly clips = signal<Clip[]>([]);
  readonly view = signal<View>('flagged');
  readonly index = signal(0);
  readonly bulkMin = signal(5.5);
  readonly error = signal('');

  readonly visible = computed(() => this.clips().filter(IN_VIEW[this.view()]));
  readonly current = computed(() => this.visible()[this.index()] ?? null);
  /** Caption being edited. Resets to the saved caption whenever the current clip changes. */
  readonly draft = linkedSignal(() => this.current()?.caption ?? '');
  readonly dirty = computed(() => this.draft().trim() !== (this.current()?.caption ?? ''));

  readonly counts = computed(() => {
    const c = this.clips();
    const n = (v: View) => c.filter(IN_VIEW[v]).length;
    return {
      total: c.length, flagged: n('flagged'), keep: n('keep'), dropped: n('dropped'), all: c.length,
      accepted: c.filter((x) => x.review === 'accepted').length,
      rejected: c.filter((x) => x.review === 'rejected').length,
    };
  });
  /** Share of clips in this view that have a decision. */
  readonly progress = computed(() => {
    const v = this.visible();
    return v.length ? Math.round((100 * v.filter((c) => c.review).length) / v.length) : 0;
  });

  constructor() {
    this.load();
  }

  load(): void {
    this.http.get<Clip[]>('/api/clips').subscribe({
      next: (rows) => {
        this.clips.set(rows);
        // Start on "flagged" only when something is flagged, so the first screen is never empty.
        if (this.view() === 'flagged' && !this.counts().flagged) this.setView('keep');
      },
      error: () => this.error.set('Could not load /api/clips. Is "python -m vde review" running?'),
    });
  }

  setView(v: View): void {
    this.view.set(v);
    this.index.set(0);
  }

  /** "video_s000_01" -> ["video", "_s000_01"], so the piece number stays visible when the name is cut. */
  splitId(id: string): [string, string] {
    const m = id.match(/^(.*?)(_s\d+(?:_\d+)?)$/);
    return m ? [m[1], m[2]] : [id, ''];
  }

  select(i: number): void {
    this.index.set(i);
  }

  move(step: number): void {
    const n = this.visible().length;
    if (n) this.index.set(Math.min(Math.max(this.index() + step, 0), n - 1));
  }

  decide(review: Clip['review']): void {
    const clip = this.current();
    if (!clip) return;
    // Update the screen at once, then save. Roll back if the save fails.
    const before = clip.review;
    this.patch(clip.id, { review });
    this.http.post('/api/review', { id: clip.id, review }).subscribe({
      error: () => {
        this.patch(clip.id, { review: before });
        this.error.set(`Saving ${clip.id} failed`);
      },
    });
    if (review) this.move(1);
  }

  saveCaption(): void {
    const clip = this.current();
    const caption = this.draft().trim();
    if (!clip || !caption || !this.dirty()) return;
    const before = clip.caption;
    this.patch(clip.id, { caption, caption_edited: true });
    this.http.post('/api/caption', { id: clip.id, caption }).subscribe({
      error: () => {
        this.patch(clip.id, { caption: before });
        this.error.set(`Saving the caption of ${clip.id} failed`);
      },
    });
  }

  bulkAccept(): void {
    this.http.post<{ changed: number }>('/api/bulk', { field: 'aesthetic', min: this.bulkMin() }).subscribe({
      next: () => this.load(),
      error: () => this.error.set('Bulk accept failed'),
    });
  }

  onKey(e: KeyboardEvent): void {
    const tag = (e.target as HTMLElement | null)?.tagName;
    if (tag === 'TEXTAREA') {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        this.saveCaption();
      }
      return;
    }
    if (tag === 'INPUT') return;
    const actions: Record<string, () => void> = {
      a: () => this.decide('accepted'),
      r: () => this.decide('rejected'),
      u: () => this.decide(null),
      j: () => this.move(1),
      k: () => this.move(-1),
      ArrowRight: () => this.move(1),
      ArrowLeft: () => this.move(-1),
    };
    const fn = actions[e.key];
    if (fn) {
      e.preventDefault();
      fn();
    }
  }

  private patch(id: string, change: Partial<Clip>): void {
    this.clips.update((rows) => rows.map((r) => (r.id === id ? { ...r, ...change } : r)));
  }
}
