/** Where to draw the stock bar and the reorder mark, as percentages. */
export function stockLevel(qty: number, reorderAt: number): { fill: number; mark: number } {
  // The reorder mark sits at half way until stock is more than twice that level.
  const full = Math.max(qty, reorderAt * 2);
  if (full === 0) return { fill: 0, mark: 0 };
  return { fill: (qty / full) * 100, mark: (reorderAt / full) * 100 };
}
