import { HttpClient } from '@angular/common/http';
import { Component, computed, inject, linkedSignal, signal } from '@angular/core';
import { DatePipe, DecimalPipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import { Profile, ProjectService } from '../../project';

export interface Custom { fps?: number; max_frames?: number; width?: number; height?: number; }

/** What a profile plus the user's own values really produce (same rules as vde/export.py resolve_profile). */
export function effective(p: Profile, c: Custom) {
  const fps = c.fps ? Math.max(1, Math.round(c.fps)) : p.fps;
  const max = c.max_frames ? Math.max(p.mult + 1, Math.floor((c.max_frames - 1) / p.mult) * p.mult + 1) : p.max;
  const r16 = (v: number) => Math.max(64, Math.floor(v / 16) * 16);
  const sizes = c.width && c.height ? [[r16(c.width), r16(c.height)] as [number, number]] : p.buckets;
  return { fps, max, sizes, seconds: fps ? max / fps : null };
}

export const sizeText = (sizes: [number, number][] | null) =>
  sizes ? sizes.map(([w, h]) => `${w}×${h}`).join(', ') : 'Same as the source';

/** Step 4: export the approved clips in the format a trainer expects. */
@Component({
  selector: 'app-export',
  imports: [DatePipe, DecimalPipe, RouterLink],
  templateUrl: './export.html',
  styleUrl: './export.css',
})
export class Export {
  readonly ps = inject(ProjectService);
  private readonly http = inject(HttpClient);
  readonly sizeText = sizeText;

  readonly profiles = computed(() => Object.entries(this.ps.project()?.profiles ?? {}).map(([id, p]) => ({ id, ...p, eff: effective(p, {}) })));
  private readonly s = computed(() => this.ps.project()?.settings.export);
  readonly profile = linkedSignal(() => this.s()?.profile ?? 'wan21');
  readonly name = linkedSignal(() => this.s()?.name ?? 'dataset');
  readonly custom = linkedSignal<Custom>(() => ({ ...(this.s()?.custom ?? {}) }));
  readonly useCustom = linkedSignal(() => Object.values(this.s()?.custom ?? {}).some((v) => !!v));

  readonly chosen = computed(() => this.ps.project()?.profiles[this.profile()] ?? null);
  readonly result = computed(() => {
    const p = this.chosen();
    return p ? effective(p, this.useCustom() ? this.custom() : {}) : null;
  });
  readonly ready = computed(() => this.ps.project()?.run?.ready_to_export ?? 0);
  readonly lastExport = computed(() => {
    const j = this.ps.job();
    return j?.kind === 'export' && j.state === 'done' ? j.result : null;
  });
  readonly summary = signal<{ name: string; markdown: string } | null>(null);

  setCustom(key: keyof Custom, value: string): void {
    const n = Number(value);
    this.custom.update((c) => ({ ...c, [key]: value === '' || !Number.isFinite(n) || n <= 0 ? undefined : n }));
  }

  export(): void {
    const custom = this.useCustom() ? this.custom() : {};
    const params = { name: this.name().trim(), profile: this.profile(), custom };
    this.ps.saveSettings({ export: params }, () => this.ps.startJob('export', params));
  }

  viewSummary(name: string): void {
    this.http.get<{ markdown: string }>(`/api/datasets/${encodeURIComponent(name)}/summary`).subscribe({
      next: (r) => this.summary.set({ name, markdown: r.markdown }),
      error: (e) => this.ps.fail(e),
    });
  }
}
