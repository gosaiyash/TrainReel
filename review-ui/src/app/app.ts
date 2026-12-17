import { Component, computed, inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { TASK_NAMES } from './labels';
import { ProjectService } from './project';

/** App frame: brand, the four steps with live counts, the running task, and the current page. */
@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  templateUrl: './app.html',
  styleUrl: './app.css',
})
export class App {
  readonly ps = inject(ProjectService);
  readonly taskNames = TASK_NAMES;

  readonly steps = computed(() => {
    const p = this.ps.project();
    return [
      { path: '/sources', n: 1, name: 'Sources', note: p ? `${p.footage.usable} videos` : '' },
      { path: '/process', n: 2, name: 'Process', note: p?.run ? `${p.run.clips} clips` : 'Not yet' },
      { path: '/review', n: 3, name: 'Review', note: p?.run ? `${p.run.needs_check} to check` : '' },
      { path: '/export', n: 4, name: 'Export', note: p?.run ? `${p.run.ready_to_export} ready` : '' },
    ];
  });

  readonly pct = computed(() => {
    const j = this.ps.job();
    return j && j.total ? Math.round((100 * j.done) / j.total) : 0;
  });

  constructor() {
    this.ps.load();
  }
}
