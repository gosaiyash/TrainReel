import { afterNextRender, DestroyRef, Directive, ElementRef, inject, input, output } from '@angular/core';

/**
 * Emits true when the element comes near the viewport and false when it leaves.
 * Used to load (and play) a card's video only while it is on screen, and to load the next page
 * of cards when the bottom of the grid comes into view.
 */
@Directive({
  selector: '[appInView]',
})
export class InView {
  /** How early to react, as a CSS margin around the viewport. */
  readonly inViewMargin = input('300px');
  readonly appInView = output<boolean>();

  private readonly el = inject<ElementRef<HTMLElement>>(ElementRef);

  constructor() {
    let observer: IntersectionObserver | undefined;
    afterNextRender(() => {
      if (typeof IntersectionObserver === 'undefined') {
        this.appInView.emit(true); // very old browser or test DOM: just treat everything as visible
        return;
      }
      observer = new IntersectionObserver(([entry]) => this.appInView.emit(entry.isIntersecting), {
        rootMargin: this.inViewMargin(),
      });
      observer.observe(this.el.nativeElement);
    });
    inject(DestroyRef).onDestroy(() => observer?.disconnect());
  }
}
