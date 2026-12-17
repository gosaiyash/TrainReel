import { Component, computed, input, output, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { Clip, Decision, splitId } from '../clip';
import { barPct, gradeAccuracy, gradeQuality, reasonName, SCORES, statusOf, Thresholds } from '../labels';
import { InView } from '../in-view';

/**
 * One clip in the grid. Shows a poster image at once; the looping preview video is created only
 * while the card is on screen and removed when it scrolls away, so a long grid stays light.
 */
@Component({
  selector: 'app-clip-card',
  imports: [DecimalPipe, InView],
  templateUrl: './clip-card.html',
  styleUrl: './clip-card.css',
  host: { role: 'listitem', '[class.selected]': 'selected()', '[attr.data-selected]': 'selected()' },
})
export class ClipCard {
  readonly clip = input.required<Clip>();
  readonly selected = input(false);
  /** The project's quality rules, so the card's grades match the filters. */
  readonly thresholds = input<Thresholds | undefined>(undefined);
  readonly pick = output<void>();
  readonly decide = output<Decision>();

  readonly inView = signal(false);
  readonly videoReady = signal(false);

  readonly state = computed(() => statusOf(this.clip()));
  readonly name = computed(() => splitId(this.clip().id));
  readonly quality = computed(() => gradeQuality(this.clip().aesthetic, this.thresholds()));
  readonly accuracy = computed(() => gradeAccuracy(this.clip()));
  readonly qualityPct = computed(() => barPct(this.clip().aesthetic, 1, 10));
  readonly accuracyPct = computed(() => barPct(this.clip().align, 0.15, 0.35));
  readonly reasonName = reasonName;
  readonly scores = SCORES;

  onView(visible: boolean): void {
    this.inView.set(visible);
    if (!visible) this.videoReady.set(false);
  }

  act(event: Event, decision: Decision): void {
    event.stopPropagation(); // a quick action must not also select the card
    this.decide.emit(decision);
  }
}
