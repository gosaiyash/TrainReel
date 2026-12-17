import { HttpClient } from '@angular/common/http';
import { Component, computed, inject, linkedSignal, signal } from '@angular/core';
import { DecimalPipe, PercentPipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import { DEFAULT_THRESHOLDS, reasonName, Thresholds } from '../../labels';
import { ProjectService } from '../../project';

interface Rule {
  key: keyof Thresholds;
  name: string;
  help: string;
  min: number;
  max: number;
  step: number;
  show: (v: number) => string;
}

const pct = (d: number) => (v: number) => `${(v * 100).toFixed(d)}%`;

/** Quality rules in plain words. dup_threshold is left out: it only takes effect when footage is processed again. */
export const RULES: Rule[] = [
  { key: 'min_aesthetic', name: 'Minimum visual quality', help: 'Clips that look worse than this (0-10) are filtered out.', min: 0, max: 8, step: 0.1, show: (v) => `${v.toFixed(1)} / 10` },
  { key: 'min_sharpness', name: 'Minimum sharpness', help: 'Higher is stricter about blur.', min: 0, max: 300, step: 5, show: (v) => v.toFixed(0) },
  { key: 'min_motion', name: 'Minimum movement', help: 'Filters out clips that look like a still photo.', min: 0, max: 0.02, step: 0.001, show: pct(1) },
  { key: 'max_motion', name: 'Maximum movement', help: 'Filters out shaky or very fast clips.', min: 0.05, max: 0.6, step: 0.01, show: pct(0) },
  { key: 'min_brightness', name: 'Darkest allowed', help: 'Average brightness below this is too dark.', min: 0, max: 0.3, step: 0.01, show: pct(0) },
  { key: 'max_brightness', name: 'Brightest allowed', help: 'Average brightness above this is washed out.', min: 0.7, max: 1, step: 0.01, show: pct(0) },
  { key: 'max_text_overlay', name: 'Text on screen allowed', help: 'Share of the picture covered by subtitles, titles or logos. 0.3% already catches small text.', min: 0, max: 0.05, step: 0.001, show: pct(1) },
  { key: 'max_sideways', name: 'Rotation sensitivity', help: 'Lower flags more clips as turned sideways.', min: 0.05, max: 1, step: 0.05, show: (v) => v.toFixed(2) },
  { key: 'min_align', name: 'Caption check strictness', help: 'AI captions scoring below this get a "Check the caption" mark. They are not removed.', min: 0.1, max: 0.3, step: 0.01, show: (v) => v.toFixed(2) },
];

interface RulePreview { kept: number; clips: number; needs_check: number; reasons: Record<string, number>; }

/** Step 2: cut footage into clips, check them, write captions, tune the quality rules. */
@Component({
  selector: 'app-process',
  imports: [DecimalPipe, PercentPipe, RouterLink],
  templateUrl: './process.html',
  styleUrl: './process.css',
})
export class Process {
  readonly ps = inject(ProjectService);
  private readonly http = inject(HttpClient);
  readonly rulesList = RULES;
  readonly reasonName = reasonName;

  readonly run = computed(() => this.ps.project()?.run ?? null);
  readonly footage = computed(() => this.ps.project()?.footage);
  private readonly s = computed(() => this.ps.project()?.settings);

  // Processing settings, starting from the saved ones
  readonly clipMin = linkedSignal(() => this.s()?.clip_min ?? 1);
  readonly clipMax = linkedSignal(() => this.s()?.clip_max ?? 10);
  readonly defaultCaption = linkedSignal(() => this.s()?.default_caption ?? '');
  readonly useAi = linkedSignal(() => this.s()?.use_ai ?? true);
  readonly target = linkedSignal(() => this.s()?.target_clips ?? 200);
  readonly allClips = signal(false);

  readonly reasons = computed(() =>
    Object.entries(this.run()?.reasons ?? {}).sort((a, b) => b[1] - a[1]).map(([k, n]) => ({ name: reasonName(k), n })));
  readonly maxReason = computed(() => Math.max(1, ...this.reasons().map((r) => r.n)));

  /** Videos still needed for the goal, from this project's keep rate. */
  readonly moreVideos = computed(() => {
    const r = this.run();
    if (!r?.estimate.kept_per_video) return null;
    return Math.max(0, Math.ceil(this.target() / r.estimate.kept_per_video) - r.sources);
  });

  // ---------- quality rules ----------
  private readonly saved = computed<Thresholds>(() => ({ ...DEFAULT_THRESHOLDS, ...(this.ps.project()?.filters.own ?? {}) }));
  readonly rules = linkedSignal<Thresholds>(() => this.saved());
  readonly rulesChanged = computed(() => RULES.some((r) => this.rules()[r.key] !== this.saved()[r.key]));
  readonly rulePreview = signal<RulePreview | null>(null);
  private previewTimer?: ReturnType<typeof setTimeout>;

  // ---------- results of the advanced tools ----------
  readonly result = (kind: string) => {
    const j = this.ps.job();
    return j?.kind === kind && j.state === 'done' ? j.result : null;
  };

  private settingsChange() {
    return { clip_min: this.clipMin(), clip_max: this.clipMax(), default_caption: this.defaultCaption(),
             use_ai: this.useAi(), target_clips: this.target() };
  }

  process(): void {
    this.ps.saveSettings(this.settingsChange(), () => this.ps.startJob('process'));
  }

  saveGoal(): void {
    this.ps.saveSettings({ target_clips: this.target() });
  }

  caption(): void {
    this.ps.startJob('caption', { all_clips: this.allClips() });
  }

  setRule(key: keyof Thresholds, value: number): void {
    this.rules.update((r) => ({ ...r, [key]: value }));
    clearTimeout(this.previewTimer);
    this.previewTimer = setTimeout(() => this.previewRules(), 250);
  }

  previewRules(): void {
    if (!this.run()) return;
    this.http.post<RulePreview>('/api/filters/preview', { thresholds: this.rules() }).subscribe({
      next: (p) => this.rulePreview.set(p),
      error: (e) => this.ps.fail(e),
    });
  }

  saveRules(): void {
    this.http.post<RulePreview>('/api/filters', { thresholds: this.rules() }).subscribe({
      next: () => {
        this.rulePreview.set(null);
        this.ps.load();
      },
      error: (e) => this.ps.fail(e),
    });
  }

  resetRules(): void {
    this.rules.set({ ...DEFAULT_THRESHOLDS });
    this.previewRules();
  }
}
