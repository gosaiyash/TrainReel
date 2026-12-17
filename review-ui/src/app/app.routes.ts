import { Routes } from '@angular/router';
import { Export } from './pages/export/export';
import { Process } from './pages/process/process';
import { ReviewPage } from './pages/review/review';
import { Sources } from './pages/sources/sources';

export const routes: Routes = [
  { path: 'sources', component: Sources, title: '1 Sources · TrainReel' },
  { path: 'process', component: Process, title: '2 Process · TrainReel' },
  { path: 'review', component: ReviewPage, title: '3 Review · TrainReel' },
  { path: 'export', component: Export, title: '4 Export · TrainReel' },
  { path: '', pathMatch: 'full', redirectTo: 'sources' },
  { path: '**', redirectTo: 'sources' },
];
