import { HttpClient } from '@angular/common/http';
import { afterNextRender, Component, ElementRef, inject, input, output, signal } from '@angular/core';

interface Listing {
  path: string;
  parent: string | null;
  dirs: { name: string; path: string }[];
  videos_here: number;
}

/**
 * A folder picker for the footage folder. Browsers cannot hand a web page a real folder path,
 * so the local server lists folders (GET /api/fs) and the user clicks through them.
 */
@Component({
  selector: 'app-folder-picker',
  templateUrl: './folder-picker.html',
  styleUrl: './folder-picker.css',
  host: { '(document:keydown.escape)': 'closed.emit()' },
})
export class FolderPicker {
  private readonly http = inject(HttpClient);
  private readonly el = inject<ElementRef<HTMLElement>>(ElementRef);
  readonly start = input<string>('');
  readonly chosen = output<string>();
  readonly closed = output<void>();

  readonly listing = signal<Listing | null>(null);
  readonly error = signal('');

  constructor() {
    afterNextRender(() => {
      this.open(this.start());
      this.el.nativeElement.querySelector<HTMLElement>('.dialog')?.focus();
    });
  }

  open(path: string): void {
    this.error.set('');
    this.http.get<Listing>('/api/fs', { params: { path } }).subscribe({
      next: (l) => this.listing.set(l),
      error: (e) => {
        this.error.set(e?.error?.error ?? 'Cannot open this folder');
        if (!this.listing()) this.open(''); // start from the drives / home instead
      },
    });
  }
}
