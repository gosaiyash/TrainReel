import { Component, computed, inject, linkedSignal, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import { FolderPicker } from '../../folder-picker/folder-picker';
import { COMMONS_TOPICS, licenseName, licenseShort, OWN_LICENSES, SKIP_REASONS } from '../../labels';
import { ProjectService } from '../../project';

/** Step 1: where the footage comes from (your own folder and/or Wikimedia Commons). */
@Component({
  selector: 'app-sources',
  imports: [DecimalPipe, RouterLink, FolderPicker],
  templateUrl: './sources.html',
  styleUrl: './sources.css',
})
export class Sources {
  readonly ps = inject(ProjectService);
  readonly topics = COMMONS_TOPICS;
  readonly ownLicenses = OWN_LICENSES;
  readonly licenseName = licenseName;
  readonly licenseShort = licenseShort;
  readonly skipNames = SKIP_REASONS;

  readonly footage = computed(() => this.ps.project()?.footage);
  readonly missing = computed(() => (this.footage()?.count ?? 0) - (this.footage()?.usable ?? 0));
  readonly picking = signal(false);
  readonly showAll = signal(false);
  readonly videos = computed(() => {
    const v = this.footage()?.videos ?? [];
    return this.showAll() ? v : v.slice(0, 10);
  });

  // License for own footage
  readonly license = signal('OWNED');
  readonly author = signal('');
  readonly confirmed = signal(false);

  // Wikimedia Commons, starting from the saved choices
  private readonly fetch = computed(() => this.ps.project()?.settings.fetch);
  readonly categories = linkedSignal(() => this.fetch()?.categories ?? []);
  readonly maxVideos = linkedSignal(() => this.fetch()?.max_videos ?? 20);
  readonly maxMb = linkedSignal(() => this.fetch()?.max_mb ?? 500);
  readonly custom = signal('');
  readonly customCats = computed(() => this.categories().filter((c) => !this.topics.some((t) => t.category === c)));
  /** Result of the last "Check what's available". */
  readonly preview = computed(() => {
    const j = this.ps.job();
    return j?.kind === 'preview_commons' && j.state === 'done' ? j.result : null;
  });
  readonly entries = (o: Record<string, number> | undefined) => Object.entries(o ?? {});

  choose(path: string): void {
    this.picking.set(false);
    this.ps.saveSettings({ footage_dir: path });
  }

  applyLicense(): void {
    if (!this.confirmed()) return;
    this.ps.setFolderLicense(this.license(), this.author().trim());
    this.confirmed.set(false);
  }

  toggle(category: string): void {
    this.categories.update((c) => (c.includes(category) ? c.filter((x) => x !== category) : [...c, category]));
  }

  addCustom(): void {
    const c = this.custom().trim().replace(/^Category:/i, '');
    if (c && !this.categories().includes(c)) this.categories.update((list) => [...list, c]);
    this.custom.set('');
  }

  private params() {
    return { categories: this.categories(), max_videos: this.maxVideos(), max_mb: this.maxMb() };
  }

  check(): void {
    this.ps.saveSettings({ fetch: this.params() });
    this.ps.startJob('preview_commons', this.params());
  }

  download(): void {
    this.ps.saveSettings({ fetch: this.params() });
    this.ps.startJob('fetch', this.params());
  }
}
