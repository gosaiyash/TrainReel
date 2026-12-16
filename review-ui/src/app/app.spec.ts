import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { App, Clip } from './app';

function clip(id: string, extra: Partial<Clip> = {}): Clip {
  return {
    id, caption: `caption ${id}`, license: 'CC0-1.0', status: 'keep', reasons: [], needs_review: false,
    review: null, sharpness: 100, motion: 0.05, brightness: 0.5, aesthetic: 6, align: 0.3, duration: 3, ...extra,
  };
}

describe('App', () => {
  let http: HttpTestingController;

  async function setup(rows: Clip[]) {
    TestBed.configureTestingModule({
      imports: [App],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(App);
    http.expectOne('/api/clips').flush(rows);
    await fixture.whenStable();
    return { fixture, app: fixture.componentInstance, el: fixture.nativeElement as HTMLElement };
  }

  const key = (k: string) => document.dispatchEvent(new KeyboardEvent('keydown', { key: k }));

  afterEach(() => http.verify());

  it('shows flagged clips first and the counts', async () => {
    const { el } = await setup([clip('a'), clip('b', { needs_review: true }), clip('c', { status: 'drop' })]);
    expect(el.querySelector('h2')?.textContent).toContain('b');
    expect(el.querySelector('.stats')?.textContent).toContain('3 clips');
    expect(el.querySelector('.tab.active')?.textContent).toMatch(/flagged\s*1/);
  });

  it('opens on "keep" when nothing is flagged', async () => {
    const { app } = await setup([clip('a'), clip('b')]);
    expect(app.view()).toBe('keep');
    expect(app.current()?.id).toBe('a');
  });

  it('A key accepts, posts, and moves to the next clip', async () => {
    const { app, fixture, el } = await setup([clip('a'), clip('b')]);
    app.setView('keep');
    key('a');
    const req = http.expectOne('/api/review');
    expect(req.request.body).toEqual({ id: 'a', review: 'accepted' });
    req.flush({ changed: 1 });
    await fixture.whenStable();
    expect(app.clips()[0].review).toBe('accepted');
    expect(el.querySelector('h2')?.textContent).toContain('b');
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

  it('dropped tab offers an override accept', async () => {
    const { app, fixture, el } = await setup([clip('a'), clip('b', { status: 'drop', reasons: ['low_aesthetic'] })]);
    app.setView('dropped');
    await fixture.whenStable();
    expect(el.querySelector('.chip')?.textContent).toContain('low_aesthetic');
    expect(el.querySelector('.accept')?.textContent).toContain('Override');
  });

  it('clicking the list selects a clip; progress counts decisions', async () => {
    const { app, fixture, el } = await setup([clip('a', { review: 'accepted' }), clip('b')]);
    (el.querySelectorAll('.list button')[1] as HTMLButtonElement).click();
    await fixture.whenStable();
    expect(app.current()?.id).toBe('b');
    expect(app.progress()).toBe(50);
  });

  it('splitId keeps the scene/piece suffix', async () => {
    const { app } = await setup([clip('a')]);
    expect(app.splitId('Some_video_s000_02')).toEqual(['Some_video', '_s000_02']);
    expect(app.splitId('plain')).toEqual(['plain', '']);
  });

  it('shows burned-in text and sideways scores, with "–" for older manifests', async () => {
    const { app, fixture, el } = await setup([
      clip('a', { status: 'drop', reasons: ['burned_in_text', 'sideways'], text_overlay: 0.0362, sideways: 0.708 }),
      clip('b'),
    ]);
    app.setView('all');
    await fixture.whenStable();
    const text = el.querySelector('main')?.textContent ?? '';
    expect(text).toContain('3.6% of frame');
    expect(text).toContain('0.708');
    expect([...el.querySelectorAll('.chip.drop')].map((c) => c.textContent?.trim())).toEqual(['burned_in_text', 'sideways']);
    app.select(1);
    await fixture.whenStable();
    const dds = [...el.querySelectorAll('dt')].map((dt) => [dt.textContent, dt.nextElementSibling?.textContent?.trim()]);
    expect(dds).toContainEqual(['Burned-in text', '–']);
    expect(dds).toContainEqual(['Sideways', '–']);
  });

  it('an empty caption box explains how to get captions', async () => {
    const { el } = await setup([clip('a', { caption: '' })]);
    const box = el.querySelector('textarea') as HTMLTextAreaElement;
    expect(box.value).toBe('');
    expect(box.placeholder).toContain('vde caption');
  });

  it('marks VLM captions and shows the hint on hover; "edited" wins', async () => {
    const { app, fixture, el } = await setup([
      clip('a', { caption_source: 'vlm', caption_hint: 'animals in Malaga' }),
      clip('b', { caption_source: 'vlm', caption_edited: true }),
    ]);
    const tag = el.querySelector('.caption small.vlm');
    expect(tag?.textContent).toContain('written by VLM');
    expect(tag?.getAttribute('title')).toContain('animals in Malaga');
    app.select(1);
    await fixture.whenStable();
    expect(el.querySelector('.caption small.vlm')).toBeNull();
    expect(el.querySelector('.caption small')?.textContent).toContain('edited');
  });

  it('shows an error when the API is down', async () => {
    TestBed.configureTestingModule({ imports: [App], providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(App);
    http.expectOne('/api/clips').flush('x', { status: 0, statusText: 'down' });
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelector('[role=alert]')?.textContent).toContain('vde review');
  });
});
