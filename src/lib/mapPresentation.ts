/** Keep small maps readable without magnifying the whole world or crowding dense maps. */
export function mapLabelScale(zoom: number, crews: number): number {
  if (!Number.isFinite(zoom) || zoom <= 0 || crews > 40) return 1;
  return Math.max(1, Math.min(crews <= 8 ? 2.4 : 1.5, (crews <= 8 ? .88 : .75) / zoom));
}
