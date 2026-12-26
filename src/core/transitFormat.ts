import type { TransitSyncSummary } from './types';

export interface FormattedTransitScorecard {
  hidden: boolean;
  sourceText: string;
  sourceTitle: string;
  couplingText: string;
  otpText: string;
  delayText: string;
  headwayText: string;
  modesText: string;
  provenanceText: string;
}

function cleanZero(val: number): number {
  return Math.abs(val) < 0.05 ? 0 : val;
}

function formatSigned(val: number, suffix: string): string {
  const c = cleanZero(val);
  const sign = c > 0 ? '+' : '';
  return `${sign}${c.toFixed(1)}${suffix}`;
}

function truncateMiddle(text: string, maxLen: number): string {
  if (text.length <= maxLen) return text;
  return `${text.slice(0, maxLen - 1).trimEnd()}…`;
}

export function isTransitArmSymmetric(a: TransitSyncSummary, b: TransitSyncSummary): boolean {
  return (
    a.feedName === b.feedName &&
    a.serviceDate === b.serviceDate &&
    a.windowStart === b.windowStart &&
    a.windowEnd === b.windowEnd
  );
}

function topRejectionText(rejected?: Record<string, number>): string {
  if (!rejected) return '';
  let bestKey = '';
  let bestVal = 0;
  let total = 0;
  for (const [k, v] of Object.entries(rejected)) {
    if (typeof v !== 'number' || !Number.isFinite(v) || v <= 0) continue;
    total += v;
    if (v > bestVal) {
      bestVal = v;
      bestKey = k;
    }
  }
  return total > 0 ? `${total} rejected (top: ${bestKey}=${bestVal})` : '';
}

export function formatTransitScorecard(
  summary: TransitSyncSummary | null,
  baselineArm: TransitSyncSummary | null = null,
  otherArmHasTransit = false
): FormattedTransitScorecard {
  if (!summary) {
    if (otherArmHasTransit) {
      return {
        hidden: false,
        sourceText: '—',
        sourceTitle: '',
        couplingText: 'No GTFS schedule in active arm',
        otpText: '—',
        delayText: '—',
        headwayText: '—',
        modesText: '—',
        provenanceText: 'Paired arm includes GTFS schedule data; toggle A/B to inspect it.',
      };
    }
    return {
      hidden: true,
      sourceText: '—',
      sourceTitle: '',
      couplingText: '—',
      otpText: '—',
      delayText: '—',
      headwayText: '—',
      modesText: '—',
      provenanceText: '',
    };
  }

  const fullSource = `${summary.feedName} · ${summary.serviceDate} ${summary.windowStart}–${summary.windowEnd}`;
  const shortFeed = truncateMiddle(summary.feedName, 44);
  const sourceText = `${shortFeed} · ${summary.serviceDate} ${summary.windowStart}–${summary.windowEnd}`;
  const couplingText = `Schedule-coupled · ${summary.tripsMatched}/${summary.tripsInWindow} trips (${summary.stopsObserved} stops)`;

  const symmetric = baselineArm !== null && isTransitArmSymmetric(summary, baselineArm);
  const hasComparable = symmetric && baselineArm !== null && baselineArm.stopsObserved > 0 && summary.stopsObserved > 0;
  const asymTag = baselineArm !== null && !symmetric ? ' (asymmetric GTFS)' : '';

  let otpText = 'No stop events';
  let delayText = '—';
  let headwayText = '—';

  if (summary.stopsObserved > 0) {
    const otpDelta = hasComparable
      ? ` (Δ ${formatSigned(summary.onTimePct - baselineArm.onTimePct, ' pp')} vs A)`
      : asymTag;
    const p50Delta = hasComparable
      ? ` (Δ ${formatSigned(summary.delayP50Sec - baselineArm.delayP50Sec, 's')})`
      : '';
    const bunchDelta = hasComparable
      ? ` (Δ ${formatSigned(summary.bunchingPct - baselineArm.bunchingPct, ' pp')})`
      : '';
    otpText = `${summary.onTimePct.toFixed(1)}%${otpDelta}`;
    delayText = `${cleanZero(summary.delayP50Sec).toFixed(1)}s / ${cleanZero(summary.delayP90Sec).toFixed(1)}s${p50Delta}`;
    headwayText = `${summary.headwayCvMean.toFixed(2)} / ${summary.bunchingPct.toFixed(1)}%${bunchDelta}`;
  }

  const tram = summary.byMode.tram;
  const bus = summary.byMode.bus;
  const tramOtp = tram.stopsObserved > 0 ? `${tram.onTimePct.toFixed(0)}%` : '—';
  const busOtp = bus.stopsObserved > 0 ? `${bus.onTimePct.toFixed(0)}%` : '—';
  const tramLabel = tram.trips > 0 ? `Tram ${tram.trips} (${tramOtp})` : 'Tram 0 (none)';
  const busLabel = bus.trips > 0 ? `Bus ${bus.trips} (${busOtp})` : 'Bus 0 (none)';
  const modesText = `${tramLabel} · ${busLabel}`;

  const provParts: string[] = [];
  if (summary.stopsObserved === 0) {
    const rej = topRejectionText(summary.tripsRejected);
    provParts.push(
      rej
        ? `No stop events after warmup (${rej}). Check service date/window.`
        : 'No stop events observed after warmup. Check service date/window.'
    );
  } else {
    provParts.push(`Snap ${summary.meanStopSnapDistM.toFixed(1)} m`);
    provParts.push(`Mean ${formatSigned(summary.meanDelaySec, 's')}`);
    if (typeof summary.overtakeCount === 'number' && summary.overtakeCount > 0) {
      provParts.push(`${summary.overtakeCount} overtake(s)`);
    }
    const rej = topRejectionText(summary.tripsRejected);
    if (rej) provParts.push(rej);
    const topLines = summary.lines
      .slice(0, 3)
      .map((ln) => `${ln.mode === 'tram' ? 'T' : 'B'}${ln.line} ${ln.onTimePct.toFixed(0)}%`);
    if (topLines.length > 0) provParts.push(topLines.join(' · '));
  }
  if (summary.singleSeedWarning) provParts.push('1 seed · no CI');

  return {
    hidden: false,
    sourceText,
    sourceTitle: fullSource,
    couplingText,
    otpText,
    delayText,
    headwayText,
    modesText,
    provenanceText: provParts.join(' · '),
  };
}
