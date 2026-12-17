/** Sources, Process and Export pages: what they show and what they send to the server. */
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { Type } from '@angular/core';
import { ProjectService } from '../project';
import { fakeProject } from '../testing';
import { Sources } from './sources/sources';
import { Process } from './process/process';
import { effective, Export } from './export/export';

let http: HttpTestingController;

async function render<T>(component: Type<T>, project = fakeProject()) {
  TestBed.configureTestingModule({ imports: [component], providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])] });
  http = TestBed.inject(HttpTestingController);
  TestBed.inject(ProjectService).project.set(project);
  const fixture = TestBed.createComponent(component);
  await fixture.whenStable();
  return { fixture, page: fixture.componentInstance, el: fixture.nativeElement as HTMLElement };
}

const text = (el: Element | null | undefined) => el?.textContent?.replace(/\s+/g, ' ').trim() ?? '';
const button = (el: HTMLElement, label: string) =>
  [...el.querySelectorAll('button')].find((b) => text(b).startsWith(label)) as HTMLButtonElement;

afterEach(() => http.verify());

describe('Sources page', () => {
  it('lists footage with short license names, plain meanings on hover, and counts', async () => {
    const { el } = await render(Sources);
    expect(text(el.querySelector('.summary'))).toMatch(/3\s*videos, 30\s*MB\. 2\s*usable, 1\s*without a license\./);
    expect(text(el.querySelector('.list'))).toContain('Yours');
    expect(text(el.querySelector('.list'))).toContain('CC BY-SA 3.0');
    expect(el.querySelectorAll('.list tbody td')[6].getAttribute('title')).toBe('Free with credit, share alike (CC BY-SA 3.0)');
    expect(text(el.querySelector('.list'))).toContain('None');
  });

  it('licenses own footage only after the user confirms', async () => {
    const { fixture, el, page } = await render(Sources);
    const apply = button(el, 'Apply to 1 video');
    expect(apply.disabled).toBe(true);
    page.author.set('Yash');
    page.confirmed.set(true);
    await fixture.whenStable();
    apply.click();
    expect(http.expectOne('/api/footage/license').request.body).toEqual({ license: 'OWNED', author: 'Yash' });
  });

  it('checks Wikimedia Commons with the chosen topics and limits', async () => {
    const { fixture, el, page } = await render(Sources);
    button(el, 'Sea and waves').click();
    page.maxVideos.set(5);
    await fixture.whenStable();
    button(el, 'Check availability').click();
    expect(http.expectOne('/api/settings').request.body.fetch.categories).toEqual(['Videos of waterfalls', 'Videos of the sea']);
    const job = http.expectOne('/api/jobs').request.body;
    expect(job).toEqual({ kind: 'preview_commons', params: { categories: ['Videos of waterfalls', 'Videos of the sea'], max_videos: 5, max_mb: 500 } });
  });
});

describe('Process page', () => {
  it('saves the clip settings, then starts processing', async () => {
    const { fixture, el, page } = await render(Process);
    page.clipMax.set(8);
    await fixture.whenStable();
    button(el, 'Process again').click();
    const save = http.expectOne('/api/settings');
    expect(save.request.body).toMatchObject({ clip_min: 1, clip_max: 8, use_ai: true });
    save.flush(fakeProject().settings);
    http.expectOne('/api/project').flush(fakeProject());
    expect(http.expectOne('/api/jobs').request.body).toEqual({ kind: 'process', params: {} });
  });

  it('shows the results and why clips were filtered out, in plain words', async () => {
    const { el } = await render(Process);
    expect(text(el.querySelector('.summary'))).toMatch(/10\s*videos became 40\s*clips: 15\s*ready, 25\s*filtered out, 3\s*with a caption to check\./);
    expect(text(el.querySelector('.reasons'))).toMatch(/Same as another clip\s*12/);
    expect(text(el.querySelector('.goal-text'))).toContain('about 1.5 ready clips');
    expect(text(el.querySelector('.goal-text'))).toContain('about 124 more videos'); // 200 / 1.5 = 134 - 10 already
  });

  it('previews quality rules without saving, then saves them', async () => {
    const { fixture, el, page } = await render(Process);
    page.setRule('min_aesthetic', 6);
    page.previewRules();
    const preview = http.expectOne('/api/filters/preview');
    expect(preview.request.body.thresholds.min_aesthetic).toBe(6);
    preview.flush({ kept: 5, clips: 40, needs_check: 1, reasons: {} });
    await fixture.whenStable();
    expect(text(el.querySelector('.preview-line'))).toMatch(/5\s*of 40 clips are ready/);
    button(el, 'Save rules').click();
    http.expectOne('/api/filters').flush({ kept: 5 });
    http.expectOne('/api/project').flush(fakeProject());
    await new Promise((r) => setTimeout(r, 300)); // the debounced preview from setRule fires too
    http.match('/api/filters/preview');
  });
});

describe('Export page', () => {
  it('shows each model with its resolution, frame rate and length', async () => {
    const { el } = await render(Export);
    const wan = text(el.querySelector('.profile'));
    expect(wan).toContain('832×480, 480×832, 624×624');
    expect(wan).toContain('16 fps');
    expect(wan).toContain('81 frames (5.1 s)');
    expect(text(el.querySelectorAll('.profile')[2])).toContain('Same as the source');
  });

  it('rounds custom values the way trainers need', () => {
    const p = fakeProject().profiles['wan21'];
    expect(effective(p, { fps: 12, max_frames: 50, width: 650, height: 370 })).toEqual({ fps: 12, max: 49, sizes: [[640, 368]], seconds: 49 / 12 });
    expect(effective(p, {}).sizes).toEqual(p.buckets);
  });

  it('exports with the chosen model and custom settings, and lists past exports', async () => {
    const { fixture, el, page } = await render(Export);
    expect(text(el.querySelector('.list'))).toContain('dataset');
    (el.querySelector('#p-ltx') as HTMLInputElement).click();
    page.useCustom.set(true);
    page.setCustom('fps', '12');
    await fixture.whenStable();
    expect(text(el.querySelector('.result-line'))).toContain('12 fps');
    button(el, 'Export 12 clips').click();
    const save = http.expectOne('/api/settings');
    expect(save.request.body.export).toEqual({ name: 'dataset', profile: 'ltx', custom: { fps: 12 } });
    save.flush(fakeProject().settings);
    http.expectOne('/api/project').flush(fakeProject());
    expect(http.expectOne('/api/jobs').request.body).toEqual({ kind: 'export', params: { name: 'dataset', profile: 'ltx', custom: { fps: 12 } } });
  });

  it('opens the training summary', async () => {
    const { fixture, el } = await render(Export);
    button(el, 'Summary').click();
    http.expectOne('/api/datasets/dataset/summary').flush({ markdown: '# Training Content Summary' });
    await fixture.whenStable();
    expect(text(el.querySelector('.sheet pre'))).toContain('Training Content Summary');
  });
});
