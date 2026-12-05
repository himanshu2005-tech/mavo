import { expect, it } from 'vitest';
import { mapLabelScale } from './mapPresentation';

it('keeps two-agent maps readable without changing world coordinates', () => {
  expect(mapLabelScale(.55, 2) * .55).toBeCloseTo(.88);
  expect(mapLabelScale(1.1, 2)).toBe(1);
});
it('bounds compensation and preserves dense-map overview behavior', () => {
  expect(mapLabelScale(.1, 2)).toBe(2.4);
  expect(mapLabelScale(.3, 24)).toBe(1.5);
  expect(mapLabelScale(.1, 500)).toBe(1);
  for (const zoom of [0, -1, NaN, Infinity]) expect(mapLabelScale(zoom, 2)).toBe(1);
});
