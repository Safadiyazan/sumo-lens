import { execFileSync } from 'node:child_process';
import { describe, expect, it } from 'vitest';
import { decodeSumoVizSync, encodeSumoViz } from '../src/core/sumoviz';
import { computeKpis } from '../src/core/kpis';
import { formatTransitScorecard } from '../src/core/transitFormat';
import type { SumoVizBundle, TransitSyncSummary } from '../src/core/types';

function runPyJson<T>(script: string): T {
  const out = execFileSync('python3', ['-c', script], {
    cwd: process.cwd(),
    encoding: 'utf-8',
  });
  return JSON.parse(out.trim()) as T;
}

function makeBaseBundle(): SumoVizBundle {
  const frameTimes = new Float32Array([0, 2]);
  const frameOffsets = new Uint32Array([0, 1, 2]);
  const vehId = new Uint32Array([1, 1]);
  const dxMeters = new Float32Array([0, 10]);
  const dyMeters = new Float32Array([0, 0]);
  const headingU16 = new Uint16Array([0, 0]);
  const speedU16 = new Uint16Array([500, 500]);
  const vType = new Uint8Array([5, 5]);
  const base: SumoVizBundle = {
    manifest: {
      schemaVersion: 1,
      name: 'GTFS Test Bundle',
      coordMode: 'wgs84',
      originLon: 8.54,
      originLat: 47.375,
      dt: 2,
      duration: 2,
      warmupSec: 0,
      seedCount: 1,
      freeFlowSpeedMps: 13.89,
      haltingThresholdMps: 0.1,
      vTypes: ['car', 'bus', 'truck', 'bike', 'pedestrian', 'rail'],
      network: {
        lanes: [{ id: 'e1_0', pts: [0, 0, 50, 0], width: 3.2 }],
        transitStops: [{ id: 'gtfs_tram_1_4', name: 'HB', dx: 12, dy: 2, mode: 'tram' }],
      },
      transit: {
        source: 'gtfs-static',
        feedName: 'ZVV / VBZ 2027 (CC0)',
        serviceDate: '2027-01-13',
        windowStart: '07:30',
        windowEnd: '08:30',
        couplingMode: 'sumo_schedule_coupled',
        tripsInWindow: 100,
        tripsMatched: 82,
        tripsRejected: { singleStopOnly: 5, noStopMatch: 3, disconnectedRoute: 10 },
        stopsObserved: 240,
        onTimePct: 87.5,
        delayP50Sec: 12.4,
        delayP90Sec: 95.0,
        meanDelaySec: 21.3,
        headwayCvMean: 0.18,
        bunchingPct: 4.2,
        meanStopSnapDistM: 7.3,
        byMode: {
          tram: { trips: 68, stopsObserved: 200, onTimePct: 89.0, delayP50Sec: 10.0, delayP90Sec: 88.0 },
          bus: { trips: 14, stopsObserved: 40, onTimePct: 80.0, delayP50Sec: 24.5, delayP90Sec: 132.0 },
        },
        lines: [{ line: '14', mode: 'tram', trips: 12, stopsObserved: 36, onTimePct: 91.7, delayP50Sec: 8.5 }],
        singleSeedWarning: true,
      },
    },
    frameCount: 2,
    frameTimes,
    frameOffsets,
    vehId,
    dxMeters,
    dyMeters,
    headingU16,
    speedU16,
    vType,
    kpis: undefined as never,
  };
  base.kpis = computeKpis(base);
  return base;
}

describe('gtfs_pt_sync (pure stdlib, CI-safe without sumo/duarouter)', () => {
  it('parses GTFS HH:MM:SS including post-midnight times and classifies extended route_type codes', () => {
    const res = runPyJson<{
      t0: number;
      tLate: number;
      tBad: number | null;
      modes: Record<string, string | null>;
    }>(`
import json, sys
sys.path.insert(0, "tools")
import gtfs_pt_sync as g
print(json.dumps({
  "t0": g.parse_gtfs_time_sec("07:30:00"),
  "tLate": g.parse_gtfs_time_sec("25:15:30"),
  "tBad": g.parse_gtfs_time_sec("25:99:00"),
  "modes": {
    "0": g.classify_gtfs_mode("0"),
    "900": g.classify_gtfs_mode("900"),
    "906": g.classify_gtfs_mode("906"),
    "3": g.classify_gtfs_mode("3"),
    "700": g.classify_gtfs_mode("700"),
    "716": g.classify_gtfs_mode("716"),
    "800": g.classify_gtfs_mode("800"),
    "1": g.classify_gtfs_mode("1"),
    "2": g.classify_gtfs_mode("2"),
    "100": g.classify_gtfs_mode("100"),
    "4": g.classify_gtfs_mode("4"),
  }
}))
`);
    expect(res.t0).toBe(27000);
    expect(res.tLate).toBe(25 * 3600 + 15 * 60 + 30);
    expect(res.tBad).toBeNull();
    expect(res.modes['0']).toBe('tram');
    expect(res.modes['900']).toBe('tram');
    expect(res.modes['906']).toBe('tram');
    expect(res.modes['3']).toBe('bus');
    expect(res.modes['700']).toBe('bus');
    expect(res.modes['716']).toBe('bus');
    expect(res.modes['800']).toBe('bus');
    expect(res.modes['1']).toBeNull();
    expect(res.modes['2']).toBeNull();
    expect(res.modes['100']).toBeNull();
    expect(res.modes['4']).toBeNull();
  });

  it('resolves calendar exceptions and falls back to the first regular Wednesday when out of range', () => {
    const res = runPyJson<{
      exact: string[];
      exactFallback: boolean;
      fb: string[];
      fbDate: string;
      fbFlag: boolean;
    }>(`
import io, json, sys, zipfile
sys.path.insert(0, "tools")
import gtfs_pt_sync as g

buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as zf:
  zf.writestr("calendar.txt",
    "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\\n"
    "svc_wed,0,0,1,0,0,0,0,20270101,20270131\\n"
    "svc_rm,0,0,1,0,0,0,0,20270101,20270131\\n"
  )
  zf.writestr("calendar_dates.txt",
    "service_id,date,exception_type\\n"
    "svc_rm,20270113,2\\n"
    "svc_add,20270113,1\\n"
  )
buf.seek(0)
with zipfile.ZipFile(buf, "r") as zf:
  s1, d1, f1 = g.resolve_active_services(zf, "2027-01-13")
  s2, d2, f2 = g.resolve_active_services(zf, "2029-05-09")
print(json.dumps({"exact": sorted(s1), "exactFallback": f1, "fb": sorted(s2), "fbDate": d2, "fbFlag": f2}))
`);
    expect(res.exact).toEqual(['svc_add', 'svc_wed']);
    expect(res.exactFallback).toBe(false);
    expect(res.fbFlag).toBe(true);
    expect(res.fbDate).toBe('20270106');
    expect(res.fb).toEqual(['svc_rm', 'svc_wed']);
  });

  it('snaps stops with heading gating, dedicated/OSM bonus, clamped positions, and mode radius caps', () => {
    const res = runPyJson<{
      picked: string | null;
      startPos: number;
      endPos: number;
      rejectedFarBus: boolean;
      acceptedTram40m: string | null;
      rejectedOpposite: boolean;
    }>(`
import json, sys
sys.path.insert(0, "tools")
import gtfs_pt_sync as g

lanes = [
  g.PtLaneInfo("opp_0", "opp", 60.0, [0.0, 0.0, 60.0, 0.0], True, True, False, False),
  g.PtLaneInfo("car_0", "car", 60.0, [60.0, 2.0, 0.0, 2.0], True, True, False, False),
  g.PtLaneInfo("pt_0", "pt", 18.0, [60.0, 3.0, 42.0, 3.0], True, True, True, True),
]
# Travel West (-1, 0): should reject opp_0 (Eastbound), prefer dedicated+OSM pt_0, clamp within [0, 18]
r1 = g.snap_stop_to_lane(59.0, 3.0, -1.0, 0.0, "tram", lanes, {"pt_0": [(1.0, 15.0)]})
# Distance 40m: rejected for bus (35m cap), accepted for tram (45m cap)
far_lanes = [g.PtLaneInfo("t_0", "t", 50.0, [0.0, 40.0, 50.0, 40.0], True, True, False, False)]
r_bus = g.snap_stop_to_lane(25.0, 0.0, 1.0, 0.0, "bus", far_lanes, {})
r_tram = g.snap_stop_to_lane(25.0, 0.0, 1.0, 0.0, "tram", far_lanes, {})
# Pure opposite heading
r_opp = g.snap_stop_to_lane(25.0, 0.0, -1.0, 0.0, "tram", [lanes[0]], {})
print(json.dumps({
  "picked": r1[0].lane_id if r1 else None,
  "startPos": r1[1] if r1 else -1,
  "endPos": r1[2] if r1 else -1,
  "rejectedFarBus": r_bus is None,
  "acceptedTram40m": r_tram[0].lane_id if r_tram else None,
  "rejectedOpposite": r_opp is None,
}))
`);
    expect(res.picked).toBe('pt_0');
    expect(res.startPos).toBeGreaterThanOrEqual(0);
    expect(res.endPos).toBeLessThanOrEqual(18);
    expect(res.endPos).toBeGreaterThan(res.startPos);
    expect(res.rejectedFarBus).toBe(true);
    expect(res.acceptedTram40m).toBe('t_0');
    expect(res.rejectedOpposite).toBe(true);
  });

  it('evaluates --stop-output XML for OTP, P50/P90 delay, headway CV, bunching %, and warmup filter', () => {
    const res = runPyJson<{
      stopsObserved: number;
      onTimePct: number;
      delayP50Sec: number;
      delayP90Sec: number;
      bunchingPct: number;
      headwayCvMean: number;
      tramTrips: number;
      busTrips: number;
    }>(`
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, "tools")
import gtfs_pt_sync as g

with tempfile.TemporaryDirectory() as td:
  d = Path(td)
  meta = {
    "source": "gtfs-static",
    "feedName": "Test",
    "serviceDate": "2027-01-13",
    "windowStart": "07:30",
    "windowEnd": "08:30",
    "tripsInWindow": 4,
    "tripsMatched": 4,
    "tripsRejected": {},
    "meanStopSnapDistM": 5.0,
    "transitStops": [],
    "scheduledEvents": [
      {"vehId": "t0", "busStop": "bs1", "mode": "tram", "line": "14", "schedArrivalSec": 10.0, "schedUntilSec": 30.0},
      {"vehId": "t1", "busStop": "bs1", "mode": "tram", "line": "14", "schedArrivalSec": 100.0, "schedUntilSec": 120.0},
      {"vehId": "t2", "busStop": "bs1", "mode": "tram", "line": "14", "schedArrivalSec": 400.0, "schedUntilSec": 420.0},
      {"vehId": "t3", "busStop": "bs1", "mode": "tram", "line": "14", "schedArrivalSec": 700.0, "schedUntilSec": 720.0},
      {"vehId": "b1", "busStop": "bs2", "mode": "bus", "line": "31", "schedArrivalSec": 200.0, "schedUntilSec": 220.0},
    ],
  }
  stop_xml = (
    '<?xml version="1.0" encoding="UTF-8"?>\\n<stops>\\n'
    '  <stopinfo id="t0" busStop="bs1" started="10.0" ended="30.0"/>\\n'
    '  <stopinfo id="t1" busStop="bs1" started="110.0" ended="130.0"/>\\n'
    '  <stopinfo id="t2" busStop="bs1" started="420.0" ended="440.0"/>\\n'
    '  <stopinfo id="t3" busStop="bs1" started="550.0" ended="570.0"/>\\n'
    '  <stopinfo id="b1" busStop="bs2" started="350.0" ended="370.0"/>\\n'
    '</stops>\\n'
  )
  mp = d / "meta.json"
  sp = d / "stop.xml"
  mp.write_text(json.dumps(meta))
  sp.write_text(stop_xml)
  summary, _ = g.evaluate_gtfs_stop_output(sp, mp, warmup_sec=60.0, seed_count=1)
  print(json.dumps({
    "stopsObserved": summary["stopsObserved"],
    "onTimePct": summary["onTimePct"],
    "delayP50Sec": summary["delayP50Sec"],
    "delayP90Sec": summary["delayP90Sec"],
    "bunchingPct": summary["bunchingPct"],
    "headwayCvMean": summary["headwayCvMean"],
    "tramTrips": summary["byMode"]["tram"]["trips"],
    "busTrips": summary["byMode"]["bus"]["trips"],
  }))
`);
    // t0 excluded by warmup_sec=60; remaining delays: t1=+10, t2=+20, t3=-150 (early), b1=+150 (late)
    expect(res.stopsObserved).toBe(4);
    expect(res.onTimePct).toBe(50.0);
    expect(res.delayP50Sec).toBe(15.0);
    expect(res.delayP90Sec).toBe(111.0);
    // t1->t2 sched hw 300, act hw 310 (ok); t2->t3 sched hw 300, act hw 130 (< 150 => bunched!)
    expect(res.bunchingPct).toBe(50.0);
    expect(res.headwayCvMean).toBeGreaterThan(0);
    expect(res.tramTrips).toBe(3);
    expect(res.busTrips).toBe(1);
  });

  it('rejects ZIP path traversal members', () => {
    const res = runPyJson<{ blockedDotDot: boolean; blockedAbs: boolean }>(`
import io, json, sys, zipfile
sys.path.insert(0, "tools")
import gtfs_pt_sync as g

buf1 = io.BytesIO()
with zipfile.ZipFile(buf1, "w") as zf:
  zf.writestr("../evil.txt", "x")
buf1.seek(0)
b1 = False
try:
  with zipfile.ZipFile(buf1, "r") as zf:
    g._validate_zip_archive(zf)
except ValueError:
  b1 = True

buf2 = io.BytesIO()
with zipfile.ZipFile(buf2, "w") as zf:
  zf.writestr("/abs.txt", "x")
buf2.seek(0)
b2 = False
try:
  with zipfile.ZipFile(buf2, "r") as zf:
    g._validate_zip_archive(zf)
except ValueError:
  b2 = True

print(json.dumps({"blockedDotDot": b1, "blockedAbs": b2}))
`);
    expect(res.blockedDotDot).toBe(true);
    expect(res.blockedAbs).toBe(true);
  });
});

describe('SUMOVIZ v1 GTFS schema round-trip & validation', () => {
  it('round-trips valid manifest.transit and network.transitStops through encode/decode', () => {
    const bundle = makeBaseBundle();
    const encoded = encodeSumoViz(bundle);
    const decoded = decodeSumoVizSync(encoded);
    expect(decoded.manifest.transit?.feedName).toBe('ZVV / VBZ 2027 (CC0)');
    expect(decoded.manifest.transit?.tripsMatched).toBe(82);
    expect(decoded.manifest.transit?.onTimePct).toBe(87.5);
    expect(decoded.manifest.network?.transitStops).toHaveLength(1);
    expect(decoded.manifest.network?.transitStops?.[0].mode).toBe('tram');
  });

  it('rejects corrupt manifest.transit and network.transitStops fields', () => {
    const badCases: Array<(b: SumoVizBundle) => void> = [
      (b) => {
        (b.manifest.transit as unknown as Record<string, unknown>).couplingMode = 'kinematic_overlay';
      },
      (b) => {
        (b.manifest.transit as TransitSyncSummary).onTimePct = 105;
      },
      (b) => {
        (b.manifest.transit as TransitSyncSummary).tripsMatched = -1;
      },
      (b) => {
        delete (b.manifest.transit as unknown as { byMode: { tram?: unknown } }).byMode.tram;
      },
      (b) => {
        (b.manifest.network!.transitStops![0] as unknown as Record<string, unknown>).mode = 'subway';
      },
      (b) => {
        b.manifest.network!.transitStops![0].dx = Number.NaN;
      },
      (b) => {
        (b.manifest as unknown as Record<string, unknown>).transit = null;
      },
      (b) => {
        (b.manifest.network as unknown as Record<string, unknown>).transitStops = null;
      },
      (b) => {
        (b.manifest as unknown as Record<string, unknown>).calibration = null;
      },
      (b) => {
        (b.manifest.transit as TransitSyncSummary).tripsMatched = 101;
      },
      (b) => {
        (b.manifest.transit as TransitSyncSummary).delayP90Sec = 5.0;
        (b.manifest.transit as TransitSyncSummary).delayP50Sec = 10.0;
      },
      (b) => {
        (b.manifest.transit as TransitSyncSummary).bunchingPct = 101;
      },
      (b) => {
        (b.manifest.transit as TransitSyncSummary).headwayCvMean = -0.1;
      },
      (b) => {
        (b.manifest.transit as TransitSyncSummary).lines = [{ line: '1', mode: 'subway' as 'bus', trips: 1, stopsObserved: 1, onTimePct: 50, delayP50Sec: 0 }];
      },
      (b) => {
        (b.manifest.transit as TransitSyncSummary).tripsRejected = { bad: -1 };
      },
      (b) => {
        (b.manifest.transit as TransitSyncSummary).lines = Array.from({ length: 65 }, (_, i) => ({
          line: String(i),
          mode: 'bus' as const,
          trips: 1,
          stopsObserved: 1,
          onTimePct: 50,
          delayP50Sec: 0,
        }));
      },
      (b) => {
        b.manifest.network!.transitStops = Array.from({ length: 2001 }, (_, i) => ({
          id: `s${i}`,
          name: `Stop ${i}`,
          dx: i,
          dy: 0,
          mode: 'bus' as const,
        }));
      },
    ];
    for (const mutate of badCases) {
      const b = makeBaseBundle();
      mutate(b);
      const buf = encodeSumoViz(b);
      expect(() => decodeSumoVizSync(buf)).toThrow(/Invalid|cap|must be/);
    }
  });
});

describe('Round-2 GTFS security, math parity & formatter checks', () => {
  it('blocks SSRF/non-HTTPS URLs, backslash traversal, and ZIP compression-ratio bombs', () => {
    const res = runPyJson<{
      httpBlocked: boolean;
      loopbackBlocked: boolean;
      privateBlocked: boolean;
      backslashBlocked: boolean;
      ratioBombBlocked: boolean;
    }>(`
import io, json, sys, zipfile
sys.path.insert(0, "tools")
import gtfs_pt_sync as g

def fails(fn):
  try:
    fn()
    return False
  except ValueError:
    return True

buf_bs = io.BytesIO()
with zipfile.ZipFile(buf_bs, "w") as zf:
  zf.writestr(r"foo\\..\\evil.txt", "x")
buf_bs.seek(0)

buf_bomb = io.BytesIO()
with zipfile.ZipFile(buf_bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
  zf.writestr("big.txt", "A" * (2 * 1024 * 1024))
buf_bomb.seek(0)

with zipfile.ZipFile(buf_bs, "r") as z1, zipfile.ZipFile(buf_bomb, "r") as z2:
  print(json.dumps({
    "httpBlocked": fails(lambda: g._assert_public_https_url("http://example.com/gtfs.zip")),
    "loopbackBlocked": fails(lambda: g._assert_public_https_url("https://127.0.0.1/gtfs.zip")),
    "privateBlocked": fails(lambda: g._assert_public_https_url("https://169.254.169.254/latest")),
    "backslashBlocked": fails(lambda: g._validate_zip_archive(z1)),
    "ratioBombBlocked": fails(lambda: g._validate_zip_archive(z2)),
  }))
`);
    expect(res.httpBlocked).toBe(true);
    expect(res.loopbackBlocked).toBe(true);
    expect(res.privateBlocked).toBe(true);
    expect(res.backslashBlocked).toBe(true);
    expect(res.ratioBombBlocked).toBe(true);
  });

  it('does not mark allow="all" as dedicated, counts overtakes/zero-headways, fails on missing XML, and intersects paired stops', () => {
    const res = runPyJson<{
      allDedicatedTram: boolean;
      allDedicatedBus: boolean;
      onlyTramDedicated: boolean;
      missingRaises: boolean;
      overtakeCount: number;
      bunchingPct: number;
      headwayCvPositive: boolean;
      sharedStops: number;
      baseOnlyStops: number;
      intvOnlyStops: number;
    }>(`
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, "tools")
import gtfs_pt_sync as g

at, ab, dt, db = g._lane_pt_permissions("all", "")
_, _, dt2, _ = g._lane_pt_permissions("tram", "")

with tempfile.TemporaryDirectory() as td:
  d = Path(td)
  meta = {
    "source": "gtfs-static", "feedName": "T", "serviceDate": "2027-01-13",
    "windowStart": "07:30", "windowEnd": "08:30", "tripsInWindow": 3, "tripsMatched": 3,
    "tripsRejected": {}, "meanStopSnapDistM": 4.0, "transitStops": [],
    "scheduledEvents": [
      {"vehId": "t1", "busStop": "s1", "visitIdx": 0, "mode": "tram", "line": "14", "schedArrivalSec": 100.0, "schedUntilSec": 120.0},
      {"vehId": "t2", "busStop": "s1", "visitIdx": 0, "mode": "tram", "line": "14", "schedArrivalSec": 300.0, "schedUntilSec": 320.0},
      {"vehId": "t3", "busStop": "s1", "visitIdx": 0, "mode": "tram", "line": "14", "schedArrivalSec": 500.0, "schedUntilSec": 520.0},
    ],
  }
  mp = d / "meta.json"
  mp.write_text(json.dumps(meta))
  missing_raises = False
  try:
    g.evaluate_gtfs_stop_output(d / "does_not_exist.xml", mp)
  except FileNotFoundError:
    missing_raises = True

  # t2 overtakes t1 (ended 150 < 200), t3 ties t1 (ended 200 == 200 -> zero headway retained)
  base_xml = d / "base.xml"
  base_xml.write_text(
    '<stops>'
    '<stopinfo id="t1" busStop="s1" started="180.0" ended="200.0"/>'
    '<stopinfo id="t2" busStop="s1" started="130.0" ended="150.0"/>'
    '<stopinfo id="t3" busStop="s1" started="180.0" ended="200.0"/>'
    '</stops>'
  )
  intv_xml = d / "intv.xml"
  intv_xml.write_text(
    '<stops>'
    '<stopinfo id="t1" busStop="s1" started="110.0" ended="130.0"/>'
    '<stopinfo id="t2" busStop="s1" started="305.0" ended="325.0"/>'
    '</stops>'
  )
  summary, _ = g.evaluate_gtfs_stop_output(base_xml, mp, warmup_sec=0.0)
  paired = g.compare_paired_gtfs_stop_outputs(base_xml, intv_xml, mp, warmup_sec=0.0)
  print(json.dumps({
    "allDedicatedTram": dt,
    "allDedicatedBus": db,
    "onlyTramDedicated": dt2,
    "missingRaises": missing_raises,
    "overtakeCount": summary["overtakeCount"],
    "bunchingPct": summary["bunchingPct"],
    "headwayCvPositive": summary["headwayCvMean"] > 0,
    "sharedStops": paired["sharedStops"],
    "baseOnlyStops": paired["baseOnlyStops"],
    "intvOnlyStops": paired["intvOnlyStops"],
  }))
`);
    expect(res.allDedicatedTram).toBe(false);
    expect(res.allDedicatedBus).toBe(false);
    expect(res.onlyTramDedicated).toBe(true);
    expect(res.missingRaises).toBe(true);
    expect(res.overtakeCount).toBe(1);
    // t1->t2: h_act=-50s (<100s, overtake+bunched); t2->t3: h_act=50s (<100s, bunched) => 2/2 = 100%
    expect(res.bunchingPct).toBe(100.0);
    expect(res.headwayCvPositive).toBe(true);
    expect(res.sharedStops).toBe(2);
    expect(res.baseOnlyStops).toBe(1);
    expect(res.intvOnlyStops).toBe(0);
  });

  it('formats transit scorecard cleanly (-0.0 suppression, asymmetric guard, zero-stop, paired-only note)', () => {
    const base = makeBaseBundle().manifest.transit!;
    const tinyNeg = { ...base, onTimePct: base.onTimePct - 0.02, delayP50Sec: base.delayP50Sec - 0.01 };
    const f1 = formatTransitScorecard(tinyNeg, base, true);
    expect(f1.otpText).not.toContain('-0.0');
    expect(f1.otpText).toContain('0.0 pp vs A');
    expect(f1.provenanceText).toContain('Snap 7.3 m');
    expect(f1.provenanceText).toContain('1 seed · no CI');

    const asym = { ...base, serviceDate: '2027-01-14' };
    const f2 = formatTransitScorecard(asym, base, true);
    expect(f2.otpText).toContain('asymmetric GTFS');

    const zeroStops = { ...base, stopsObserved: 0 };
    const f3 = formatTransitScorecard(zeroStops, null, false);
    expect(f3.otpText).toBe('No stop events');
    expect(f3.provenanceText).toContain('disconnectedRoute=10');

    const otherOnly = formatTransitScorecard(null, null, true);
    expect(otherOnly.hidden).toBe(false);
    expect(otherOnly.couplingText).toContain('No GTFS schedule in active arm');
  });
});
