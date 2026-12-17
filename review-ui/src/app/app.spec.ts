import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { App } from './app';
import { ProjectService } from './project';
import { fakeProject } from './testing';

describe('App shell', () => {
  let http: HttpTestingController;

  async function setup(project = fakeProject()) {
    TestBed.configureTestingModule({ imports: [App], providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])] });
    http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(App);
    http.expectOne('/api/project').flush(project);
    await fixture.whenStable();
    return { fixture, el: fixture.nativeElement as HTMLElement, ps: TestBed.inject(ProjectService) };
  }

  afterEach(() => http.verify());

  it('shows the four steps with live counts', async () => {
    const { el } = await setup();
    const steps = [...el.querySelectorAll('.step')].map((s) => s.textContent?.replace(/\s+/g, ' ').trim());
    expect(steps.map((s) => s?.replace(/\s/g, ''))).toEqual(['1Footage2usablevideos', '2Process40clips', '3Review3clipstocheck', '4Export12clipsready']);
  });

  it('shows a running task with progress, then refreshes the project when it finishes', async () => {
    ProjectService.pollMs = 5;
    const job = { id: 1, kind: 'process', state: 'running' as const, done: 3, total: 8, message: 'Cutting and checking a.mp4', result: null, error: null };
    const { fixture, el } = await setup(fakeProject({ job }));
    expect(el.querySelector('.task')?.textContent).toContain('Processing footage');
    expect(el.querySelector('.task .count')?.textContent).toContain('3 of 8');
    expect((el.querySelector('.task .bar b') as HTMLElement).style.width).toBe('38%');
    await new Promise((r) => setTimeout(r, 20));
    http.expectOne('/api/jobs').flush({ ...job, state: 'done', done: 8 });
    http.expectOne('/api/project').flush(fakeProject());
    await fixture.whenStable();
    expect(el.querySelector('.task')?.textContent).toContain('Done');
  });

  it('shows why a task failed', async () => {
    const job = { id: 1, kind: 'process', state: 'failed' as const, done: 0, total: 0, message: '', result: null,
                  error: 'ValueError: No usable videos: add footage and make sure each video has a license' };
    const { el } = await setup(fakeProject({ job }));
    expect(el.querySelector('.task.failed')?.textContent).toContain('No usable videos');
  });
});
