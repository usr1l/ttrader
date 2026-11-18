export function panelBounds(extent: number, minFirst: number, minSecond: number): [number, number] {
  const available = Math.max(1, extent - 8)
  if (available < minFirst + minSecond) {
    const compromise = minFirst / (minFirst + minSecond)
    return [compromise, compromise]
  }
  return [Math.max(0.1, minFirst / available), Math.min(0.9, 1 - minSecond / available)]
}

export function clampPanel(fraction: number, bounds: [number, number]): number {
  return Math.max(bounds[0], Math.min(bounds[1], fraction))
}
