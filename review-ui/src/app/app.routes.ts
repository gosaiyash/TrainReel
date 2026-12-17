import { Routes } from '@angular/router';
import { Export } from './pages/export/export';
import { Process } from './pages/process/process';
import { ReviewPage } from './pages/review/review';
import { Sources } from './pages/sources/sources';

export const routes: Routes = [
  { path: 'sources', component: Sources, title: 'Footage | TrainReel' },
  { path: 'process', component: Process, title: 'Process | TrainReel' },
  { path: 'review', component: ReviewPage, title: 'Review | TrainReel' },
  { path: 'export', component: Export, title: 'Export | TrainReel' },
  { path: '', pathMatch: 'full', redirectTo: 'sources' },
  { path: '**', redirectTo: 'sources' },
];
