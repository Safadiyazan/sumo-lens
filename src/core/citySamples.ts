export interface CitySample {
  /** File prefix under public/samples: `<id>-baseline.sumoviz` and `<id>-intervention.sumoviz`. */
  readonly id: string;
  readonly label: string;
  readonly subtitle: string;
}

export const CITY_SAMPLES: readonly CitySample[] = [
  { id: 'zurich', label: 'Zurich, Switzerland', subtitle: 'Bahnhofstrasse · 10×10 km · GTFS · TomTom' },
  { id: 'nyc', label: 'New York, US', subtitle: 'Times Square · 10×10 km · GTFS · TomTom' },
  { id: 'london', label: 'London, UK', subtitle: 'Trafalgar Square · 10×10 km · GTFS · TomTom' },
  { id: 'haifa', label: 'Haifa, Israel', subtitle: 'Bahai Gardens · 10×10 km · GTFS' },
  { id: 'rio', label: 'Rio de Janeiro, Brazil', subtitle: 'Centro · 10×10 km · GTFS · TomTom' },
] as const;
