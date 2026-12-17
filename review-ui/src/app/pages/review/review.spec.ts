import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { ReviewPage as App, Clip, PAGE } from './review';
import { splitId } from '../../clip';

function clip(id: string, extra: Partial<Clip> = {}): Clip {
  return {
    id, caption: `caption ${id}`, license: 'CC0-1.0', status: 'keep', reasons: [], needs_review: false,
    review: null, sharpness: 100, motion: 0.05, brightness: 0.5, aesthetic: 6, align: 0.3, duration: 3, ...extra,
  };
}

/** Stand-in for the browser's IntersectionObserver that a test can drive: nothing is "in view" until it says so. */
class FakeObserver {
  static all: FakeObserver[] = [];
  el?: Element;
  constructor(private readonly cb: (entries: { isIntersecting: boolean }[]) => void) {
    FakeObserver.all.push(this);
  }
  observe(el: Element) { this.el = el; }
  disconnect() { FakeObserver.all = FakeObserver.all.filter((o) => o !== this); }
  /** Scroll the matching elements into view. */
  static show(selector: string) {
    for (const o of [...FakeObserver.all]) if (o.el?.matches(selector)) o.cb([{ isIntersecting: true }]);
  }
}

const many = (n: number) => Array.from({ length: n }, (_, i) => clip(`c${String(i).padStart(3, '0')}`));

describe('ReviewPage', () => {
  let http: HttpTestingController;

  async function setup(rows: Clip[]) {
    TestBed.configureTestingModule({
      imports: [App],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
    http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(App);
    http.expectOne('/api/clips').flush(rows);
    await fixture.whenStable();
    return { fixture, app: fixture.componentInstance, el: fixture.nativeElement as HTMLElement };
  }

  const key = (k: string) => document.dispatchEvent(new KeyboardEvent('keydown', { key: k }));
  const cards = (el: HTMLElement) => el.querySelectorAll('app-clip-card');

  beforeEach(() => {
    FakeObserver.all = [];
    (globalThis as any).IntersectionObserver = FakeObserver;
  });
  afterEach(() => {
    http.verify();
    delete (globalThis as any).IntersectionObserver;
  });

  // ---------- views, counts, selection ----------

  it('shows flagged clips first and the counts', async () => {
    const { el } = await setup([clip('a'), clip('b', { needs_review: true }), clip('c', { status: 'drop' })]);
    expect(el.querySelector('.detail h2')?.textContent).toContain('b');
    expect(el.querySelector('.tab.active')?.textContent).toMatch(/Needs check\s*1/);
    expect(el.querySelector('.tabs')?.textContent).toMatch(/All\s*3/);
  });

  it('opens on "keep" when nothing is flagged', async () => {
    const { app } = await setup([clip('a'), clip('b')]);
    expect(app.view()).toBe('keep');
    expect(app.current()?.id).toBe('a');
  });

  it('shows a loading skeleton until the clips arrive', async () => {
    TestBed.configureTestingModule({ imports: [App], providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])] });
    http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(App);
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelectorAll('.skeleton').length).toBe(8);
    http.expectOne('/api/clips').flush([clip('a')]);
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelector('.skeleton')).toBeNull();
  });

  it('clicking a card selects it and opens the panel; Esc closes it; progress counts decisions', async () => {
    const { app, fixture, el } = await setup([clip('a', { review: 'accepted' }), clip('b')]);
    (el.querySelectorAll('app-clip-card .name')[1] as HTMLButtonElement).click();
    await fixture.whenStable();
    expect(app.current()?.id).toBe('b');
    expect(app.panelOpen()).toBe(true);
    expect(el.querySelector('.detail')?.classList).toContain('open');
    key('Escape');
    expect(app.panelOpen()).toBe(false);
    expect(app.progress()).toBe(50);
  });

  // ---------- loading more as you scroll ----------

  it('renders one page of cards and loads the next page on demand', async () => {
    const { app, fixture, el } = await setup(many(60));
    expect(cards(el).length).toBe(PAGE);
    expect(el.querySelector('.more')?.textContent).toContain(`${PAGE} of 60`);
    FakeObserver.show('.more'); // the bottom of the grid scrolls into view
    await fixture.whenStable();
    expect(cards(el).length).toBe(2 * PAGE);
    app.loadMore();
    app.loadMore(); // asking past the end is harmless
    await fixture.whenStable();
    expect(cards(el).length).toBe(60);
    expect(el.querySelector('.more')?.textContent).toContain('All 60 clips shown');
  });

  it('a new view, search or sort starts again at one page', async () => {
    const { app, fixture, el } = await setup(many(60));
    app.loadMore();
    app.setSort('aesthetic');
    await fixture.whenStable();
    expect(cards(el).length).toBe(PAGE);
  });

  it('J past the loaded page loads more and keeps the selected card rendered', async () => {
    const { app, fixture, el } = await setup(many(30));
    app.select(PAGE - 1);
    key('j');
    await fixture.whenStable();
    expect(app.index()).toBe(PAGE);
    expect(cards(el).length).toBe(30);
    expect(el.querySelector('app-clip-card[data-selected="true"] .name')?.textContent).toContain(`c0${PAGE}`);
  });

  it('cards show a poster at once and load their video only when scrolled into view', async () => {
    const { fixture, el } = await setup([clip('a')]);
    const card = cards(el)[0];
    expect(card.querySelector('img')?.getAttribute('src')).toBe('/poster/a');
    expect(card.querySelector('video')).toBeNull();
    FakeObserver.show('.media');
    await fixture.whenStable();
    expect(card.querySelector('video')?.getAttribute('src')).toBe('/media/a');
    expect(el.querySelector('.detail video')?.getAttribute('src')).toBe('/media/a/hd');
  });

  // ---------- search and sort ----------

  it('search filters by name or caption and shows an empty state', async () => {
    const { app, fixture, el } = await setup([clip('waterfall_s000_00'), clip('dog_s000_00', { caption: 'a dog runs' })]);
    app.setQuery('dog');
    await fixture.whenStable();
    expect(app.visible().map((c) => c.id)).toEqual(['dog_s000_00']);
    app.setQuery('zebra');
    await fixture.whenStable();
    expect(cards(el).length).toBe(0);
    expect(el.querySelector('.empty')?.textContent).toContain('Nothing matches "zebra"');
  });

  it('sorts by aesthetic (best first) and caption match (weakest first)', async () => {
    const { app } = await setup([clip('a', { aesthetic: 5, align: 0.3 }), clip('b', { aesthetic: 7, align: 0.2 }),
                                 clip('c', { aesthetic: 6, align: 0.25 })]);
    app.setSort('aesthetic');
    expect(app.visible().map((c) => c.id)).toEqual(['b', 'c', 'a']);
    app.setSort('match');
    expect(app.visible().map((c) => c.id)).toEqual(['b', 'c', 'a']);
    app.setSort('order');
    expect(app.visible().map((c) => c.id)).toEqual(['a', 'b', 'c']);
  });

  // ---------- decisions ----------

  it('A key accepts, posts, and moves to the next clip', async () => {
    const { app, fixture, el } = await setup([clip('a'), clip('b')]);
    app.setView('keep');
    key('a');
    const req = http.expectOne('/api/review');
    expect(req.request.body).toEqual({ id: 'a', review: 'accepted' });
    req.flush({ changed: 1 });
    await fixture.whenStable();
    expect(app.clips()[0].review).toBe('accepted');
    expect(el.querySelector('.detail h2')?.textContent).toContain('b');
  });

  it('quick buttons on a card decide that card without moving the selection, and toggle back', async () => {
    const { app, fixture, el } = await setup([clip('a'), clip('b')]);
    (cards(el)[1].querySelector('.icon.ok') as HTMLButtonElement).click();
    http.expectOne('/api/review').flush({ changed: 1 });
    await fixture.whenStable();
    expect(app.clips()[1].review).toBe('accepted');
    expect(app.index()).toBe(0);
    expect(cards(el)[1].querySelector('.badge')?.textContent).toContain('Approved');
    (cards(el)[1].querySelector('.icon.ok') as HTMLButtonElement).click(); // pressed again: undo
    expect(http.expectOne('/api/review').request.body).toEqual({ id: 'b', review: null });
  });

  it('rolls back when saving fails', async () => {
    const { app } = await setup([clip('a')]);
    app.setView('keep');
    key('r');
    http.expectOne('/api/review').flush('fail', { status: 500, statusText: 'Server Error' });
    expect(app.clips()[0].review).toBeNull();
    expect(app.error()).toContain('failed');
  });

  it('J/K move within bounds', async () => {
    const { app } = await setup([clip('a'), clip('b')]);
    app.setView('all');
    key('k');
    expect(app.index()).toBe(0);
    key('j'); key('j');
    expect(app.index()).toBe(1);
  });

  it('bulk accept posts the threshold and reloads', async () => {
    const { app } = await setup([clip('a')]);
    app.bulkMin.set(6.5);
    app.bulkAccept();
    const req = http.expectOne('/api/bulk');
    expect(req.request.body).toEqual({ field: 'aesthetic', min: 6.5 });
    req.flush({ changed: 1 });
    http.expectOne('/api/clips').flush([clip('a', { review: 'accepted' })]);
    expect(app.counts().accepted).toBe(1);
  });

  it('filtered-out tab offers "Approve anyway" and shows the reasons in plain words', async () => {
    const { app, fixture, el } = await setup([clip('a'), clip('b', { status: 'drop', reasons: ['low_aesthetic'] })]);
    app.setView('dropped');
    await fixture.whenStable();
    expect(el.querySelector('.detail .chips')?.textContent).toContain('Low visual quality');
    expect(el.querySelector('.detail .btn.accept')?.textContent).toContain('Approve anyway');
    expect(cards(el)[0].querySelector('.badge')?.textContent).toContain('Filtered out');
  });

  // ---------- captions ----------

  it('edits a caption: shows Save only when changed, posts it, Ctrl+Enter works', async () => {
    const { app, fixture, el } = await setup([clip('a')]);
    expect(el.querySelector('.save')).toBeNull();
    const ta = el.querySelector('textarea') as HTMLTextAreaElement;
    ta.value = 'a waterfall';
    ta.dispatchEvent(new Event('input'));
    await fixture.whenStable();
    expect(el.querySelector('.save')).not.toBeNull();
    ta.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', ctrlKey: true, bubbles: true }));
    const req = http.expectOne('/api/caption');
    expect(req.request.body).toEqual({ id: 'a', caption: 'a waterfall' });
    req.flush({ changed: 1 });
    expect(app.clips()[0].caption).toBe('a waterfall');
    expect(app.dirty()).toBe(false);
  });

  it('typing "a" in the caption box does not accept the clip', async () => {
    const { el } = await setup([clip('a')]);
    const ta = el.querySelector('textarea') as HTMLTextAreaElement;
    ta.dispatchEvent(new KeyboardEvent('keydown', { key: 'a', bubbles: true }));
    http.expectNone('/api/review');
  });

  it('an empty caption box explains how to get captions', async () => {
    const { el } = await setup([clip('a', { caption: '' })]);
    const box = el.querySelector('textarea') as HTMLTextAreaElement;
    expect(box.value).toBe('');
    expect(box.placeholder).toContain('let AI write them');
    expect(cards(el)[0].querySelector('.caption')?.textContent).toContain('No caption yet');
  });

  it('marks AI captions and shows the title hint on hover; "edited by you" wins', async () => {
    const { app, fixture, el } = await setup([
      clip('a', { caption_source: 'vlm', caption_hint: 'animals in Malaga' }),
      clip('b', { caption_source: 'vlm', caption_edited: true }),
    ]);
    const tag = el.querySelector('.caption-edit small.vlm');
    expect(tag?.textContent).toContain('written by AI');
    expect(tag?.getAttribute('title')).toContain('animals in Malaga');
    app.select(1);
    await fixture.whenStable();
    expect(el.querySelector('.caption-edit small.vlm')).toBeNull();
    expect(el.querySelector('.caption-edit small')?.textContent).toContain('edited by you');
  });

  // ---------- scores and errors ----------

  it('shows text-on-screen and orientation in plain words, "Not checked" for older projects', async () => {
    const { app, fixture, el } = await setup([
      clip('a', { status: 'drop', reasons: ['burned_in_text', 'sideways'], text_overlay: 0.0362, sideways: 0.708 }),
      clip('b'),
    ]);
    app.setView('all');
    await fixture.whenStable();
    const text = el.querySelector('.detail')?.textContent ?? '';
    expect(text).toContain('Yes, 3.6% of the picture');
    expect(text).toContain('Turned sideways');
    expect(el.querySelector('.detail .chips')?.textContent).toMatch(/Text on screen[\s\S]*Turned sideways/);
    app.select(1);
    await fixture.whenStable();
    const dds = [...el.querySelectorAll('.scores dt')].map((dt) => [dt.textContent, dt.nextElementSibling?.textContent?.trim()]);
    expect(dds).toContainEqual(['Text on screen', 'Not checked']);
    expect(dds).toContainEqual(['Orientation', 'Not checked']);
    expect(dds).toContainEqual(['Your decision', 'Not decided yet']);
    expect(dds).toContainEqual(['Visual quality', 'Great (6.0 of 10)']);
  });

  it('splitId keeps the scene/piece suffix', () => {
    expect(splitId('Some_video_s000_02')).toEqual(['Some_video', '_s000_02']);
    expect(splitId('plain')).toEqual(['plain', '']);
  });

  it('shows an error with a retry when the API is down', async () => {
    TestBed.configureTestingModule({ imports: [App], providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])] });
    http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(App);
    http.expectOne('/api/clips').flush('x', { status: 0, statusText: 'down' });
    await fixture.whenStable();
    const alert = fixture.nativeElement.querySelector('[role=alert]');
    expect(alert?.textContent).toContain('vde app');
    (alert.querySelector('button') as HTMLButtonElement).click();
    http.expectOne('/api/clips').flush([clip('a')]);
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelector('[role=alert]')).toBeNull();
  });
});
