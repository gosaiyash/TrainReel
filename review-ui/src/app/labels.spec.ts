import {
  gradeAccuracy, gradeLighting, gradeMovement, gradeOrientation, gradeQuality, gradeSharpness, gradeText, licenseName,
  reasonName, statusOf,
} from './labels';

describe('plain-language labels', () => {
  it('grades visual quality against the project rule', () => {
    expect(gradeQuality(6.2).label).toBe('Great');
    expect(gradeQuality(4.8).label).toBe('Good');
    expect(gradeQuality(3.9)).toEqual({ label: 'Low', tone: 'bad' });
    expect(gradeQuality(4.8, { min_aesthetic: 5 }).label).toBe('Low'); // a stricter saved rule
    expect(gradeQuality(null).label).toBe('Not checked');
  });

  it('grades caption accuracy, sharpness, movement and lighting', () => {
    expect(gradeAccuracy({ align: 0.19, needs_review: true }).label).toBe('Check it');
    expect(gradeAccuracy({ align: 0.28, needs_review: false }).label).toBe('Good');
    expect(gradeAccuracy({ align: null, needs_review: false }).label).toBe('Not checked');
    expect([gradeSharpness(10).label, gradeSharpness(60).label, gradeSharpness(400).label]).toEqual(['Blurry', 'Soft', 'Sharp']);
    expect([gradeMovement(0).label, gradeMovement(0.005).label, gradeMovement(0.05).label, gradeMovement(0.4).label])
      .toEqual(['Barely moves', 'Calm', 'Lively', 'Too shaky']);
    expect([gradeLighting(0.02).label, gradeLighting(0.5).label, gradeLighting(0.99).label]).toEqual(['Too dark', 'Good', 'Too bright']);
  });

  it('describes text on screen and orientation', () => {
    expect(gradeText(0.0362).label).toBe('Yes, 3.6% of the picture');
    expect(gradeText(0).label).toBe('None');
    expect(gradeText(undefined).label).toBe('Not checked');
    expect(gradeOrientation(0.7).label).toBe('Turned sideways');
    expect(gradeOrientation(-0.4).label).toBe('Upright');
  });

  it('names reasons, statuses and licenses for people', () => {
    expect(reasonName('duplicate')).toBe('Same as another clip');
    expect(reasonName('burned_in_text')).toBe('Text on screen');
    expect(reasonName('something_new')).toBe('something new');
    expect(statusOf({ status: 'drop', review: 'accepted' }).label).toBe('Approved');
    expect(statusOf({ status: 'keep', review: null }).label).toBe('Ready');
    expect(statusOf({ status: 'drop', review: null }).label).toBe('Filtered out');
    expect(licenseName('CC-BY-SA-3.0')).toBe('Free with credit, share alike (CC BY-SA 3.0)');
    expect(licenseName('CC-BY-4.0')).toBe('Free with credit (CC BY 4.0)');
    expect(licenseName('OWNED')).toBe('Your own footage');
    expect(licenseName(null)).toBe('No license');
  });
});
