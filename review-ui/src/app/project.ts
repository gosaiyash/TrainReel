import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { computed, inject, Injectable, signal } from '@angular/core';
import { DEFAULT_THRESHOLDS, Thresholds } from './labels';

export interface Job {
  id: number;
  kind: string;
  state: 'running' | 'done' | 'failed';
  done: number;
  total: number;
  message: string;
  result: any;
  error: string | null;
}

export interface FootageVideo {
  name: string;
  size_mb: number;
  license: string | null;
  author: string;
  usable: boolean;
  has_caption: boolean;
}

export interface Profile {
  label: string;
  fps: number | null;
  mult: number;
  min: number;
  max: number;
  buckets: [number, number][] | null;
}

export interface Dataset {
  name: string;
  path: string;
  version: string | null;
  clips: number;
  profile: string | null;
  seconds: number;
  has_summary: boolean;
  updated: number;
}

export interface Settings {
  footage_dir: string | null;
  default_caption: string;
  clip_min: number;
  clip_max: number;
  use_ai: boolean;
  target_clips: number;
  fetch: { categories: string[]; max_videos: number; max_mb: number };
  export: { name: string; profile: string; custom: { fps?: number; max_frames?: number; width?: number; height?: number } };
}

export interface Project {
  workspace: string;
  settings: Settings;
  footage: { dir: string; exists: boolean; videos: FootageVideo[]; count: number; usable: number; size_mb: number; licenses: Record<string, number> };
  run: null | {
    clips: number; sources: number; kept: number; needs_check: number; accepted: number; rejected: number;
    ready_to_export: number; captioned: number; reasons: Record<string, number>;
    estimate: { keep_rate: number; kept_per_video: number; raw_videos_needed: number | null };
  };
  datasets: Dataset[];
  filters: { defaults: Thresholds; own: Partial<Thresholds> };
  profiles: Record<string, Profile>;
  licenses: string[];
  job: Job | null;
}

/** The project shown by every page, and the one background task that may be running. */
@Injectable({ providedIn: 'root' })
export class ProjectService {
  private readonly http = inject(HttpClient);
  /** How often a running task is checked (ms). */
  static pollMs = 1000;

  readonly project = signal<Project | null>(null);
  readonly job = signal<Job | null>(null);
  readonly error = signal('');
  readonly busy = computed(() => this.job()?.state === 'running');
  readonly thresholds = computed<Thresholds>(() => ({ ...DEFAULT_THRESHOLDS, ...(this.project()?.filters.own ?? {}) }));
  private timer?: ReturnType<typeof setTimeout>;

  load(): void {
    this.http.get<Project>('/api/project').subscribe({
      next: (p) => {
        this.project.set(p);
        if (p.job) this.job.set(p.job);
        if (p.job?.state === 'running') this.poll();
      },
      error: (e) => this.fail(e, 'Could not reach the app server. Is "python -m vde app" running?'),
    });
  }

  saveSettings(change: Partial<Settings> | Record<string, unknown>, done?: () => void): void {
    this.http.post<Settings>('/api/settings', change).subscribe({
      next: (s) => {
        this.project.update((p) => (p ? { ...p, settings: s } : p));
        this.load(); // the footage folder or other choices may change what the project shows
        done?.();
      },
      error: (e) => this.fail(e),
    });
  }

  startJob(kind: string, params: Record<string, unknown> = {}): void {
    this.error.set('');
    this.http.post<Job>('/api/jobs', { kind, params }).subscribe({
      next: (j) => {
        this.job.set(j);
        this.poll();
      },
      error: (e) => this.fail(e),
    });
  }

  setFolderLicense(license: string, author: string): void {
    this.http.post('/api/footage/license', { license, author }).subscribe({ next: () => this.load(), error: (e) => this.fail(e) });
  }

  dismissJob(): void {
    this.job.set(null);
  }

  openFolder(path: string): void {
    this.http.post('/api/open', { path }).subscribe({ error: (e) => this.fail(e) });
  }

  /** Turn a server error into a sentence for the user. */
  fail(e: HttpErrorResponse, fallback = 'Something went wrong'): void {
    this.error.set(e?.error?.error ?? fallback);
  }

  private poll(): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      this.http.get<Job | null>('/api/jobs').subscribe({
        next: (j) => {
          this.job.set(j);
          if (j?.state === 'running') this.poll();
          else this.load(); // the task changed the project: counts, clips, exports
        },
        error: () => this.poll(),
      });
    }, ProjectService.pollMs);
  }
}
