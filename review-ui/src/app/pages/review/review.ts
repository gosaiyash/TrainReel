import { HttpClient } from '@angular/common/http';
import { afterNextRender, Component, computed, inject, Injector, linkedSignal, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import { Clip, Decision, splitId } from '../../clip';
import { ClipCard } from '../../clip-card/clip-card';
import { InView } from '../../in-view';
import {
  barPct, gradeAccuracy, gradeLighting, gradeMovement, gradeOrientation, gradeQuality, gradeSharpness, gradeText,
  licenseName, reasonName, SCORES, statusOf, VIEW_NAMES,
} from '../../labels';
import { ProjectService } from '../../project';

export type { Clip } from '../../clip';

export type View = 'flagged' | 'keep' | 'dropped' | 'all';
export const VIEWS: View[] = ['flagged', 'keep', 'dropped', 'all'];
export type Sort = 'order' | 'aesthetic' | 'match' | 'length';

/** Cards rendered per page; the next page loads when the bottom of the grid scrolls into view. */
export const PAGE = 24;

const IN_VIEW: Record<View, (c: Clip) => boolean> = {
  flagged: (c) => c.status === 'keep' && c.needs_review,
  keep: (c) => c.status === 'keep',
  dropped: (c) => c.status === 'drop',
  all: () => true,
};

const SORTS: Record<Sort, ((a: Clip, b: Clip) => number) | null> = {
  order: null,
  aesthetic: (a, b) => (b.aesthetic ?? -1) - (a.aesthetic ?? -1),
  match: (a, b) => (a.align ?? 9) - (b.align ?? 9), // weakest caption match first
  length: (a, b) => b.duration - a.duration,
};

@Component({
  selector: 'app-review',
  imports: [DecimalPipe, ClipCard, InView, RouterLink],
  templateUrl: './review.html',
  styleUrl: './review.css',
  host: { '(document:keydown)': 'onKey($event)' },
})
export class ReviewPage {
  private readonly http = inject(HttpClient);
  private readonly injector = inject(Injector);
  /** Quality rules of this project, so grades ("Blurry", "Too shaky") match what the filters do. */
  readonly th = inject(ProjectService).thresholds;
  readonly views = VIEWS;
  readonly viewNames = VIEW_NAMES;
  readonly splitId = splitId;
  readonly statusOf = statusOf;
  readonly reasonName = reasonName;
  readonly licenseName = licenseName;
  readonly scores = SCORES;
  readonly bar = barPct;
  readonly grade = { gradeQuality, gradeAccuracy, gradeSharpness, gradeMovement, gradeLighting, gradeText, gradeOrientation };

  readonly clips = signal<Clip[]>([]);
  readonly loading = signal(true);
  readonly view = signal<View>('flagged');
  readonly query = signal('');
  readonly sort = signal<Sort>('order');
  readonly index = signal(0);
  readonly bulkMin = signal(5.5);
  readonly error = signal('');
  /** Narrow screens only: the detail panel slides in over the grid. */
  readonly panelOpen = signal(false);

  readonly visible = computed(() => {
    const q = this.query().trim().toLowerCase();
    const rows = this.clips().filter(
      (c) => IN_VIEW[this.view()](c) && (!q || c.id.toLowerCase().includes(q) || c.caption.toLowerCase().includes(q)),
    );
    const by = SORTS[this.sort()];
    return by ? [...rows].sort(by) : rows;
  });
  /** How many cards are rendered. Resets to one page whenever the view, search or sort changes. */
  readonly limit = linkedSignal({ source: () => [this.view(), this.query(), this.sort()], computation: () => PAGE });
  readonly page = computed(() => this.visible().slice(0, this.limit()));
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
  readonly decided = computed(() => this.visible().filter((c) => c.review).length);
  /** Share of clips in this view that have a decision. */
  readonly progress = computed(() => {
    const v = this.visible();
    return v.length ? Math.round((100 * v.filter((c) => c.review).length) / v.length) : 0;
  });

  constructor() {
    this.load();
  }

  load(): void {
    this.error.set('');
    this.http.get<Clip[]>('/api/clips').subscribe({
      next: (rows) => {
        this.clips.set(rows);
        this.loading.set(false);
        // Start on "flagged" only when something is flagged, so the first screen is never empty.
        if (this.view() === 'flagged' && !this.counts().flagged) this.setView('keep');
      },
      error: () => {
        this.loading.set(false);
        this.error.set('Could not load the clips. Is "python -m vde app" running?');
      },
    });
  }

  setView(v: View): void {
    this.view.set(v);
    this.index.set(0);
  }

  setQuery(q: string): void {
    this.query.set(q);
    this.index.set(0);
  }

  setSort(s: Sort): void {
    this.sort.set(s);
    this.index.set(0);
  }

  loadMore(): void {
    if (this.limit() < this.visible().length) this.limit.update((n) => n + PAGE);
  }

  select(i: number): void {
    this.index.set(i);
    this.panelOpen.set(true);
  }

  move(step: number): void {
    const n = this.visible().length;
    if (!n) return;
    const i = Math.min(Math.max(this.index() + step, 0), n - 1);
    this.index.set(i);
    if (i >= this.limit()) this.limit.set(Math.ceil((i + 1) / PAGE) * PAGE); // keep the selected card rendered
    afterNextRender(() => document.querySelector('[data-selected="true"]')?.scrollIntoView?.({ block: 'nearest' }),
      { injector: this.injector });
  }

  /** Decide on the selected clip (keyboard, detail panel). */
  decide(review: Decision): void {
    this.decideAt(this.index(), review, true);
  }

  /** Decide on any card (its quick buttons). Moves on only for keyboard / panel decisions. */
  decideAt(i: number, review: Decision, advance = false): void {
    const clip = this.visible()[i];
    if (!clip) return;
    // Update the screen at once, then save. Roll back if the save fails.
    const before = clip.review;
    this.patch(clip.id, { review });
    this.http.post('/api/review', { id: clip.id, review }).subscribe({
      error: (e) => {
        this.patch(clip.id, { review: before });
        this.error.set(e?.error?.error ?? `Saving your decision for ${clip.id} failed`);
      },
    });
    if (advance && review) this.move(1);
  }

  saveCaption(): void {
    const clip = this.current();
    const caption = this.draft().trim();
    if (!clip || !caption || !this.dirty()) return;
    const before = clip.caption;
    this.patch(clip.id, { caption, caption_edited: true });
    this.http.post('/api/caption', { id: clip.id, caption }).subscribe({
      error: (e) => {
        this.patch(clip.id, { caption: before });
        this.error.set(e?.error?.error ?? `Saving the caption of ${clip.id} failed`);
      },
    });
  }

  bulkAccept(): void {
    this.http.post<{ changed: number }>('/api/bulk', { field: 'aesthetic', min: this.bulkMin() }).subscribe({
      next: () => this.load(),
      error: (e) => this.error.set(e?.error?.error ?? 'Bulk approve failed'),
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
    if (e.key === 'Escape' && this.panelOpen()) {
      this.panelOpen.set(false);
      return;
    }
    if (tag === 'INPUT' || tag === 'SELECT') {
      if (e.key === 'Escape') (e.target as HTMLElement).blur();
      return;
    }
    const actions: Record<string, () => void> = {
      a: () => this.decide('accepted'),
      r: () => this.decide('rejected'),
      u: () => this.decide(null),
      j: () => this.move(1),
      k: () => this.move(-1),
      ArrowRight: () => this.move(1),
      ArrowLeft: () => this.move(-1),
      '/': () => document.querySelector<HTMLInputElement>('#search')?.focus(),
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
