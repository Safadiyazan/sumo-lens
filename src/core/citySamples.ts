export interface CitySample {
  /** File prefix under public/samples: `<id>-baseline.sumoviz` and `<id>-intervention.sumoviz`. */
  readonly id: string;
  readonly label: string;
  readonly subtitle: string;
}

export const CITY_SAMPLES: readonly CitySample[] = [
  { id: 'zurich', label: 'Zurich, Switzerland', subtitle: 'Trams + buses · GTFS · TomTom' },
  { id: 'nyc', label: 'New York, US', subtitle: 'Midtown grid · TomTom' },
  { id: 'london', label: 'London, UK', subtitle: 'Oxford Circus · TomTom' },
  { id: 'haifa', label: 'Haifa, Israel', subtitle: 'Hadar · OSM only' },
  { id: 'rio', label: 'Rio de Janeiro, Brazil', subtitle: 'Centro · TomTom' },
] as const;
