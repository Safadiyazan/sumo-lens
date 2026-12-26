#!/usr/bin/env python3
"""Zero-dependency coupled GTFS-to-SUMO transit compiler & schedule-adherence evaluator.

Pure Python 3.10+ stdlib (no pandas or sumolib required):
- Safely reads local or HTTPS GTFS static ZIP feeds (size/ratio/path-traversal guards)
- Resolves active services for a target service date (calendar.txt + calendar_dates.txt)
  with explicit fallback to the first regular Wednesday when a date falls outside feed validity
- Filters to surface road/streetcar modes (tram 0/900..906, bus/trolleybus 3/700..716/800)
- Computes travel headings from shapes.txt (falling back to consecutive stop chords)
- Snaps directional stops onto vClass-permitted SUMO lanes (preferring OSM ptstops & dedicated lanes)
- Compiles topologically validated routes via `duarouter` with clamped `<busStop friendlyPos="true">`
- Evaluates SUMO `--stop-output` XML against scheduled GTFS arrival/departure times
  for On-Time Performance (-30s/+120s), P50/P90 arrival delay, Headway CV, and Bunching %
"""

from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import io
import ipaddress
import json
import math
import re
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional
from xml.sax.saxutils import quoteattr

MAX_GTFS_ZIP_BYTES = 256 * 1024 * 1024
MAX_GTFS_MEMBER_BYTES = 512 * 1024 * 1024
MAX_GTFS_TOTAL_UNCOMPRESSED_BYTES = MAX_GTFS_MEMBER_BYTES * 2
MAX_ZIP_RATIO = 25
MAX_NET_LANES_PT = 25_000
MAX_TRANSIT_STOPS_UI = 500
MAX_LINES_UI = 12

DEFAULT_OTP_EARLY_SEC = -30.0
DEFAULT_OTP_LATE_SEC = 120.0
BUNCH_RATIO_THRESHOLD = 0.50

GTFS_PRESETS: dict[str, tuple[str, str]] = {
    "zurich-vbz": (
        "https://data.stadt-zuerich.ch/dataset/vbz_fahrplandaten_gtfs/download/2027_google_transit.zip",
        "ZVV / VBZ 2027 (CC0)",
    ),
}

_WEEKDAY_COLS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_.-]+")

PtMode = Literal["tram", "bus"]


def _is_finite_num(v: object) -> bool:
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return False
    try:
        return math.isfinite(float(v))
    except OverflowError:
        return False


def _sanitize_id(raw: str, max_len: int = 40) -> str:
    cleaned = _SAFE_ID_RE.sub("_", raw.strip()).strip("_")
    return (cleaned or "x")[:max_len]


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = (p / 100.0) * (len(sorted_vals) - 1)
    lo = int(math.floor(idx))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = idx - lo
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac


def _is_unsafe_zip_path(name: str) -> bool:
    if name.startswith("/") or "\\" in name:
        return True
    return ".." in Path(name).parts


def _member_byte_cap(info: zipfile.ZipInfo) -> int:
    if info.compress_size > 0:
        return min(MAX_GTFS_MEMBER_BYTES, max(64 * 1024, info.compress_size * MAX_ZIP_RATIO))
    return MAX_GTFS_MEMBER_BYTES


class _BoundedZipStream(io.BufferedIOBase):
    """File-like wrapper that enforces decompressed byte limits while streaming a ZIP member."""

    def __init__(self, inner: io.BufferedIOBase, max_bytes: int, member_name: str) -> None:
        super().__init__()
        self._inner = inner
        self._max_bytes = max_bytes
        self._member_name = member_name
        self._read = 0

    def read(self, size: int = -1) -> bytes:
        chunk = self._inner.read(size)
        if chunk:
            self._read += len(chunk)
            if self._read > self._max_bytes:
                raise ValueError(
                    f"GTFS member {self._member_name} exceeded streamed byte cap ({self._max_bytes} B)."
                )
        return chunk

    def read1(self, size: int = -1) -> bytes:
        reader = getattr(self._inner, "read1", self._inner.read)
        chunk = reader(size)
        if chunk:
            self._read += len(chunk)
            if self._read > self._max_bytes:
                raise ValueError(
                    f"GTFS member {self._member_name} exceeded streamed byte cap ({self._max_bytes} B)."
                )
        return chunk

    def readable(self) -> bool:
        return True

    def writable(self) -> bool:
        return False

    def seekable(self) -> bool:
        return False

    def close(self) -> None:
        if not self.closed:
            try:
                self._inner.close()
            finally:
                super().close()


def _safe_zip_member(zf: zipfile.ZipFile, name: str) -> zipfile.ZipInfo:
    if _is_unsafe_zip_path(name):
        raise ValueError(f"Unsafe ZIP member path rejected: {name}")
    info = zf.getinfo(name)
    if info.file_size > MAX_GTFS_MEMBER_BYTES:
        raise ValueError(f"GTFS member {name} exceeds {MAX_GTFS_MEMBER_BYTES} byte limit.")
    if info.compress_size > 0 and info.file_size > max(64 * 1024, info.compress_size * MAX_ZIP_RATIO):
        raise ValueError(f"GTFS member {name} exceeded safe compression ratio ({MAX_ZIP_RATIO}x).")
    return info


def _open_zip_member_bounded(zf: zipfile.ZipFile, name: str) -> _BoundedZipStream:
    info = _safe_zip_member(zf, name)
    return _BoundedZipStream(zf.open(name), _member_byte_cap(info), name)


def _validate_zip_archive(zf: zipfile.ZipFile) -> None:
    total_size = 0
    for info in zf.infolist():
        if _is_unsafe_zip_path(info.filename):
            raise ValueError(f"Unsafe ZIP member path rejected: {info.filename}")
        if info.file_size > MAX_GTFS_MEMBER_BYTES:
            raise ValueError(f"GTFS member {info.filename} exceeds {MAX_GTFS_MEMBER_BYTES} byte limit.")
        if info.compress_size > 0 and info.file_size > max(64 * 1024, info.compress_size * MAX_ZIP_RATIO):
            raise ValueError(f"GTFS member {info.filename} exceeded safe compression ratio ({MAX_ZIP_RATIO}x).")
        total_size += max(0, info.file_size)
        if total_size > MAX_GTFS_TOTAL_UNCOMPRESSED_BYTES:
            raise ValueError(
                f"GTFS archive total uncompressed size exceeds {MAX_GTFS_TOTAL_UNCOMPRESSED_BYTES} byte limit."
            )


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _assert_public_https_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError(f"Only HTTPS GTFS URLs are permitted: {cleaned}")
    host = parsed.hostname
    try:
        ip_lit = ipaddress.ip_address(host)
    except ValueError:
        ip_lit = None
    if ip_lit is not None:
        if _is_forbidden_ip(ip_lit):
            raise ValueError(f"Refusing non-public GTFS host IP: {host}")
        return cleaned
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Could not resolve GTFS host {host}: {exc}") from exc
    if not infos:
        raise ValueError(f"GTFS host {host} returned no addresses.")
    for info in infos:
        addr_str = str(info[4][0])
        try:
            ip_obj = ipaddress.ip_address(addr_str)
        except ValueError:
            continue
        if _is_forbidden_ip(ip_obj):
            raise ValueError(f"Refusing GTFS host {host} resolving to non-public IP {addr_str}")
    return cleaned


class _SafeHttpsRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(  # type: ignore[override]
        self,
        req: urllib.request.Request,
        fp: io.BufferedIOBase,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> urllib.request.Request | None:
        _assert_public_https_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_gtfs_zip(url: str, dest_path: Path, *, timeout_sec: float = 90.0) -> Path:
    """Download a public HTTPS GTFS static ZIP archive (validating every redirect hop)."""
    safe_url = _assert_public_https_url(url)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    opener = urllib.request.build_opener(_SafeHttpsRedirectHandler())
    req = urllib.request.Request(safe_url, headers={"User-Agent": "SUMO-Lens/1.0"})
    total = 0
    first_chunk = b""
    try:
        with opener.open(req, timeout=max(5.0, float(timeout_sec))) as resp:
            if getattr(resp, "status", 200) != 200:
                raise RuntimeError(f"GTFS download failed with HTTP {resp.status}")
            with dest_path.open("wb") as out:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    if not first_chunk:
                        first_chunk = chunk[:4]
                        if not first_chunk.startswith(b"PK\x03\x04"):
                            raise ValueError("Downloaded GTFS payload is not a valid ZIP archive.")
                    total += len(chunk)
                    if total > MAX_GTFS_ZIP_BYTES:
                        raise ValueError(f"GTFS archive exceeded {MAX_GTFS_ZIP_BYTES} byte safety cap.")
                    out.write(chunk)
    except Exception:
        if dest_path.exists():
            try:
                dest_path.unlink()
            except OSError:
                pass
        raise
    if total < 22:
        raise ValueError("Downloaded GTFS archive is unexpectedly empty.")
    return dest_path


def parse_gtfs_time_sec(text: str) -> Optional[int]:
    """Parse GTFS `HH:MM:SS` (including service times >= 24:00:00) into seconds since midnight."""
    raw = text.strip()
    if not raw:
        return None
    parts = raw.split(":")
    if len(parts) != 3:
        return None
    try:
        h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
    except ValueError:
        return None
    if h < 0 or h > 48 or m < 0 or m >= 60 or s < 0 or s >= 60:
        return None
    return h * 3600 + m * 60 + s


def format_sec_hhmm(sec: int) -> str:
    h = (sec // 3600) % 24
    m = (sec % 3600) // 60
    return f"{h:02d}:{m:02d}"


def normalize_date_yyyymmdd(raw: str) -> str:
    digits = re.sub(r"\D+", "", raw.strip())
    if len(digits) != 8:
        raise ValueError(f"Expected GTFS service date YYYY-MM-DD or YYYYMMDD, got: {raw}")
    _dt.date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
    return digits


def classify_gtfs_mode(route_type: str) -> Optional[PtMode]:
    """Map standard & extended GTFS route_type codes to surface SUMO modes (`tram` or `bus`)."""
    raw = route_type.strip()
    if not raw:
        return None
    try:
        code = int(raw)
    except ValueError:
        return None
    if code == 0 or (900 <= code <= 906):
        return "tram"
    if code == 3 or (700 <= code <= 716) or code == 800:
        return "bus"
    return None


def _services_for_date(
    cal_rows: list[dict[str, str]],
    cal_date_rows: list[dict[str, str]],
    date_str: str,
) -> set[str]:
    dt = _dt.date(int(date_str[:4]), int(date_str[4:6]), int(date_str[6:8]))
    weekday_col = _WEEKDAY_COLS[dt.weekday()]
    active: set[str] = set()
    for r in cal_rows:
        sid = r.get("service_id", "").strip()
        start = r.get("start_date", "").strip()
        end = r.get("end_date", "").strip()
        if sid and start and end and start <= date_str <= end and r.get(weekday_col, "").strip() == "1":
            active.add(sid)
    for r in cal_date_rows:
        if r.get("date", "").strip() != date_str:
            continue
        sid = r.get("service_id", "").strip()
        exc = r.get("exception_type", "").strip()
        if not sid:
            continue
        if exc == "1":
            active.add(sid)
        elif exc == "2":
            active.discard(sid)
    return active


def resolve_active_services(zf: zipfile.ZipFile, target_date: str) -> tuple[set[str], str, bool]:
    """Resolve active GTFS service IDs for target_date, falling back to first regular Wednesday if empty."""
    norm_date = normalize_date_yyyymmdd(target_date)
    names = set(zf.namelist())
    cal_rows: list[dict[str, str]] = []
    cal_date_rows: list[dict[str, str]] = []
    if "calendar.txt" in names:
        with _open_zip_member_bounded(zf, "calendar.txt") as fh:
            cal_rows = list(csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")))  # type: ignore[arg-type]
    if "calendar_dates.txt" in names:
        with _open_zip_member_bounded(zf, "calendar_dates.txt") as fh:
            cal_date_rows = list(csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")))  # type: ignore[arg-type]

    active = _services_for_date(cal_rows, cal_date_rows, norm_date)
    if active:
        return active, norm_date, False

    # Fallback: pick the first regular Wednesday inside calendar.txt validity
    for r in cal_rows:
        if r.get("wednesday", "").strip() != "1":
            continue
        start = r.get("start_date", "").strip()
        end = r.get("end_date", "").strip()
        if len(start) != 8 or len(end) != 8:
            continue
        try:
            d_cur = _dt.date(int(start[:4]), int(start[4:6]), int(start[6:8]))
            d_end = _dt.date(int(end[:4]), int(end[4:6]), int(end[6:8]))
        except ValueError:
            continue
        days_to_wed = (2 - d_cur.weekday()) % 7
        cand = d_cur + _dt.timedelta(days=days_to_wed)
        if cand <= d_end:
            cand_str = cand.strftime("%Y%m%d")
            cand_svcs = _services_for_date(cal_rows, cal_date_rows, cand_str)
            if cand_svcs:
                print(
                    f"[warn] No GTFS services active on {norm_date}; fell back to Wednesday {cand_str} ({len(cand_svcs)} services).",
                    file=sys.stderr,
                )
                return cand_svcs, cand_str, True
    return set(), norm_date, False


@dataclass
class PtLaneInfo:
    lane_id: str
    edge_id: str
    length_m: float
    pts: list[float]
    allow_tram: bool
    allow_bus: bool
    dedicated_tram: bool
    dedicated_bus: bool


def _lane_pt_permissions(allow_attr: str, disallow_attr: str) -> tuple[bool, bool, bool, bool]:
    allow_toks = set(allow_attr.split())
    disallow_toks = set(disallow_attr.split())

    def _permits(cls: str) -> bool:
        if allow_toks:
            return cls in allow_toks or "all" in allow_toks
        return cls not in disallow_toks and "all" not in disallow_toks

    allow_tram = _permits("tram")
    allow_bus = _permits("bus")
    dedicated_tram = allow_tram and (
        ("all" not in allow_toks and "passenger" not in allow_toks) if allow_toks else "passenger" in disallow_toks
    )
    dedicated_bus = allow_bus and (
        ("all" not in allow_toks and "passenger" not in allow_toks) if allow_toks else "passenger" in disallow_toks
    )
    return allow_tram, allow_bus, dedicated_tram, dedicated_bus


def extract_pt_lanes(net_path: Path) -> tuple[list[PtLaneInfo], float, float, str]:
    """Extract WGS84-aligned non-internal lanes with tram/bus permissions and lengths."""
    tools_dir = str(Path(__file__).resolve().parent)
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from sumo_to_sumoviz import _open_xml_safe, parse_net_xml

    net_data = parse_net_xml(net_path)
    pts_by_lane: dict[str, list[float]] = {}
    for lane_obj in net_data.lanes:
        lid = str(lane_obj.get("id", ""))
        pts = lane_obj.get("pts")
        if lid and isinstance(pts, list) and len(pts) >= 4:
            pts_by_lane[lid] = [float(v) for v in pts]  # type: ignore[arg-type]

    pt_lanes: list[PtLaneInfo] = []
    raw_fh, safe_stream = _open_xml_safe(net_path)
    try:
        root: Optional[ET.Element] = None
        cur_eid: Optional[str] = None
        for event, elem in ET.iterparse(safe_stream, events=("start", "end")):
            if root is None and event == "start":
                root = elem
            tag = elem.tag.rsplit("}", 1)[-1]
            if event == "start" and tag == "edge":
                eid = elem.attrib.get("id", "")
                fn = elem.attrib.get("function", "")
                cur_eid = eid if (eid and not eid.startswith(":") and fn not in ("internal", "crossing", "walkingarea")) else None
            elif event == "end":
                if tag == "lane" and cur_eid is not None and len(pt_lanes) < MAX_NET_LANES_PT:
                    lid = elem.attrib.get("id", "")
                    pts = pts_by_lane.get(lid)
                    if pts is not None:
                        try:
                            length_m = float(elem.attrib.get("length", "0"))
                        except ValueError:
                            length_m = 0.0
                        if not math.isfinite(length_m) or length_m <= 0.0:
                            length_m = sum(
                                math.hypot(pts[i + 2] - pts[i], pts[i + 3] - pts[i + 1])
                                for i in range(0, len(pts) - 2, 2)
                            )
                        at, ab, dt, db = _lane_pt_permissions(
                            elem.attrib.get("allow", ""),
                            elem.attrib.get("disallow", ""),
                        )
                        if at or ab:
                            pt_lanes.append(
                                PtLaneInfo(
                                    lane_id=lid,
                                    edge_id=cur_eid,
                                    length_m=length_m,
                                    pts=pts,
                                    allow_tram=at,
                                    allow_bus=ab,
                                    dedicated_tram=dt,
                                    dedicated_bus=db,
                                )
                            )
                    elem.clear()
                elif tag == "edge":
                    cur_eid = None
                    elem.clear()
                    if root is not None:
                        root.clear()
    finally:
        raw_fh.close()
    return pt_lanes, net_data.origin_lon, net_data.origin_lat, net_data.coord_mode


def parse_osm_ptstops(ptstop_path: Optional[Path]) -> dict[str, list[tuple[float, float]]]:
    """Read `netconvert --ptstop-output` stop lane spans safely."""
    out: dict[str, list[tuple[float, float]]] = {}
    if ptstop_path is None or not ptstop_path.is_file():
        return out
    tools_dir = str(Path(__file__).resolve().parent)
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from sumo_to_sumoviz import _open_xml_safe

    raw_fh, safe_stream = _open_xml_safe(ptstop_path)
    try:
        for _, elem in ET.iterparse(safe_stream, events=("end",)):
            tag = elem.tag.rsplit("}", 1)[-1]
            if tag in ("busStop", "trainStop"):
                lid = elem.attrib.get("lane", "")
                if lid:
                    try:
                        s_pos = float(elem.attrib.get("startPos", "0"))
                        e_pos = float(elem.attrib.get("endPos", str(s_pos + 15.0)))
                        if math.isfinite(s_pos) and math.isfinite(e_pos):
                            out.setdefault(lid, []).append((s_pos, e_pos))
                    except ValueError:
                        pass
                elem.clear()
    except (ET.ParseError, OSError, ValueError) as exc:
        print(f"[warn] Could not read OSM ptstops ({exc}); proceeding without OSM stop bonus.", file=sys.stderr)
    finally:
        raw_fh.close()
    return out


def _project_point_onto_lane(
    px: float,
    py: float,
    pts: list[float],
) -> tuple[float, float, float, float]:
    """Return `(dist_m, pos_along_m, unit_ux, unit_uy)` for closest point on lane polyline."""
    best_dist = float("inf")
    best_pos = 0.0
    best_ux = 1.0
    best_uy = 0.0
    acc = 0.0
    for i in range(0, len(pts) - 2, 2):
        x0, y0, x1, y1 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
        vx, vy = x1 - x0, y1 - y0
        seg_sq = vx * vx + vy * vy
        seg_len = math.sqrt(seg_sq)
        if seg_len < 1e-6:
            continue
        t = max(0.0, min(1.0, ((px - x0) * vx + (py - y0) * vy) / seg_sq))
        cx = x0 + t * vx
        cy = y0 + t * vy
        d = math.hypot(px - cx, py - cy)
        if d < best_dist:
            best_dist = d
            best_pos = acc + t * seg_len
            best_ux = vx / seg_len
            best_uy = vy / seg_len
        acc += seg_len
    return best_dist, best_pos, best_ux, best_uy


def _nearest_shape_tangent(
    sx: float,
    sy: float,
    shape_xy: list[tuple[float, float]],
) -> Optional[tuple[float, float]]:
    if len(shape_xy) < 2:
        return None
    best_d = float("inf")
    best_u: Optional[tuple[float, float]] = None
    for i in range(len(shape_xy) - 1):
        x0, y0 = shape_xy[i]
        x1, y1 = shape_xy[i + 1]
        vx, vy = x1 - x0, y1 - y0
        seg_sq = vx * vx + vy * vy
        if seg_sq < 1e-4:
            continue
        t = max(0.0, min(1.0, ((sx - x0) * vx + (sy - y0) * vy) / seg_sq))
        d = math.hypot(sx - (x0 + t * vx), sy - (y0 + t * vy))
        if d < best_d:
            seg_len = math.sqrt(seg_sq)
            best_d = d
            best_u = (vx / seg_len, vy / seg_len)
    return best_u


def _dir_octant(ux: float, uy: float) -> int:
    ang = math.atan2(uy, ux)
    return int(round((ang + math.pi) / (math.pi / 4.0))) % 8


def _build_lane_grid(
    pt_lanes: list[PtLaneInfo], cell_m: float = 100.0
) -> dict[tuple[int, int], list[PtLaneInfo]]:
    grid: dict[tuple[int, int], list[PtLaneInfo]] = {}
    for lane in pt_lanes:
        xs = lane.pts[0::2]
        ys = lane.pts[1::2]
        if not xs or not ys:
            continue
        x0 = int(math.floor(min(xs) / cell_m))
        x1 = int(math.floor(max(xs) / cell_m))
        y0 = int(math.floor(min(ys) / cell_m))
        y1 = int(math.floor(max(ys) / cell_m))
        for cx in range(x0, x1 + 1):
            for cy in range(y0, y1 + 1):
                grid.setdefault((cx, cy), []).append(lane)
    return grid


def snap_stop_to_lane(
    sx: float,
    sy: float,
    ux: float,
    uy: float,
    mode: PtMode,
    pt_lanes: list[PtLaneInfo],
    osm_ptstops: dict[str, list[tuple[float, float]]],
    *,
    max_dist_m: Optional[float] = None,
    min_cos_heading: float = 0.45,
    lane_grid: Optional[dict[tuple[int, int], list[PtLaneInfo]]] = None,
    cell_m: float = 100.0,
) -> Optional[tuple[PtLaneInfo, float, float, float]]:
    """Snap a directional GTFS stop `(sx, sy, ux, uy)` to the best vClass-permitted SUMO lane.

    Returns `(lane, start_pos, end_pos, dist_m)` with `[start_pos, end_pos]` clamped inside `[0, length_m]`.
    """
    radius = max_dist_m if max_dist_m is not None else (45.0 if mode == "tram" else 35.0)
    if lane_grid is not None:
        cx0 = int(math.floor((sx - radius) / cell_m))
        cx1 = int(math.floor((sx + radius) / cell_m))
        cy0 = int(math.floor((sy - radius) / cell_m))
        cy1 = int(math.floor((sy + radius) / cell_m))
        seen_ids: set[str] = set()
        candidates: list[PtLaneInfo] = []
        for cx in range(cx0, cx1 + 1):
            for cy in range(cy0, cy1 + 1):
                for ln in lane_grid.get((cx, cy), ()):
                    if ln.lane_id not in seen_ids:
                        seen_ids.add(ln.lane_id)
                        candidates.append(ln)
    else:
        candidates = pt_lanes

    best_score = float("inf")
    best_res: Optional[tuple[PtLaneInfo, float, float, float]] = None

    for lane in candidates:
        if mode == "tram" and not lane.allow_tram:
            continue
        if mode == "bus" and not lane.allow_bus:
            continue
        if lane.length_m < 10.0:
            continue
        dist, pos_m, lux, luy = _project_point_onto_lane(sx, sy, lane.pts)
        if dist > radius:
            continue
        cos_h = ux * lux + uy * luy
        if cos_h < min_cos_heading:
            continue
        osm_spans = osm_ptstops.get(lane.lane_id)
        has_osm = bool(osm_spans) and any((s - 20.0) <= pos_m <= (e + 20.0) for s, e in osm_spans)  # type: ignore[union-attr]
        dedicated = lane.dedicated_tram if mode == "tram" else lane.dedicated_bus
        score = (
            dist
            - 12.0 * cos_h
            - (8.0 if has_osm else 0.0)
            - (6.0 if dedicated else 0.0)
            - (4.0 if lane.length_m >= 22.0 else 0.0)
        )
        if score < best_score:
            best_score = score
            half = min(lane.length_m * 0.45, 11.0 if mode == "tram" else 8.0)
            center = max(half, min(lane.length_m - half, pos_m))
            start_pos = max(0.0, center - half)
            end_pos = min(lane.length_m, center + half)
            if end_pos - start_pos < 2.0:
                start_pos = 0.0
                end_pos = lane.length_m
            best_res = (lane, round(start_pos, 2), round(end_pos, 2), round(dist, 2))
    return best_res


def _parse_surviving_route_stops(rou_path: Path) -> dict[str, list[str]]:
    """Return `{veh_id: [busStop_id, ...]}` actually emitted by `duarouter`."""
    surviving: dict[str, list[str]] = {}
    if not rou_path.is_file():
        return surviving
    tools_dir = str(Path(__file__).resolve().parent)
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from sumo_to_sumoviz import _open_xml_safe

    raw_fh, safe_stream = _open_xml_safe(rou_path)
    try:
        root: Optional[ET.Element] = None
        cur_vid: Optional[str] = None
        cur_stops: list[str] = []
        for event, elem in ET.iterparse(safe_stream, events=("start", "end")):
            if root is None and event == "start":
                root = elem
            tag = elem.tag.rsplit("}", 1)[-1]
            if event == "start" and tag == "vehicle":
                cur_vid = elem.attrib.get("id", "") or None
                cur_stops = []
            elif event == "end":
                if tag == "stop" and cur_vid is not None:
                    bs = elem.attrib.get("busStop", "")
                    if bs:
                        cur_stops.append(bs)
                elif tag == "vehicle":
                    if cur_vid is not None:
                        surviving[cur_vid] = cur_stops
                    cur_vid = None
                    cur_stops = []
                    if root is not None:
                        root.clear()
                elem.clear()
    finally:
        raw_fh.close()
    return surviving


def verify_gtfs_stop_lanes_parity(
    net_base: Path, net_intv: Path, stops_add_path: Path, *, tol_m: float = 1.0
) -> None:
    """Assert that every lane referenced in gtfs_pt_stops.add.xml exists on net_intv with matching length."""
    tools_dir = str(Path(__file__).resolve().parent)
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from sumo_to_sumoviz import _open_xml_safe

    needed_lanes: set[str] = set()
    raw_fh, safe_stream = _open_xml_safe(stops_add_path)
    try:
        for _, elem in ET.iterparse(safe_stream, events=("end",)):
            if elem.tag.rsplit("}", 1)[-1] == "busStop":
                lid = elem.attrib.get("lane", "")
                if lid:
                    needed_lanes.add(lid)
            elem.clear()
    finally:
        raw_fh.close()

    if not needed_lanes:
        return

    def _read_lane_lengths(net_p: Path) -> dict[str, float]:
        lens: dict[str, float] = {}
        fh, stream = _open_xml_safe(net_p)
        try:
            root: Optional[ET.Element] = None
            for event, elem in ET.iterparse(stream, events=("start", "end")):
                if root is None and event == "start":
                    root = elem
                if event == "end":
                    tag = elem.tag.rsplit("}", 1)[-1]
                    if tag == "lane":
                        lid = elem.attrib.get("id", "")
                        if lid in needed_lanes:
                            try:
                                lens[lid] = float(elem.attrib.get("length", "0"))
                            except ValueError:
                                lens[lid] = 0.0
                    elif tag == "edge" and root is not None:
                        root.clear()
                    elem.clear()
        finally:
            fh.close()
        return lens

    base_lens = _read_lane_lengths(net_base)
    intv_lens = _read_lane_lengths(net_intv)
    missing_base = sorted(needed_lanes - set(base_lens))
    missing_intv = sorted(needed_lanes - set(intv_lens))
    if missing_base or missing_intv:
        raise ValueError(
            f"GTFS stop lane parity failed (missing on base={missing_base[:5]}, missing on intv={missing_intv[:5]})."
        )
    drifted = [
        f"{lid} ({base_lens[lid]:.1f}m vs {intv_lens[lid]:.1f}m)"
        for lid in sorted(needed_lanes)
        if abs(base_lens[lid] - intv_lens[lid]) > tol_m
    ]
    if drifted:
        raise ValueError(f"GTFS stop lane length parity failed (>{tol_m}m): {drifted[:5]}")


def _make_bus_stop_id(mode: PtMode, sid: str, octant: int) -> str:
    clean = _sanitize_id(sid, 24)
    if len(sid.strip()) > 20 or clean != sid.strip():
        digest = hashlib.sha1(sid.strip().encode("utf-8")).hexdigest()[:6]
        return f"gtfs_{mode}_{clean[:17]}_{digest}_{octant}"
    return f"gtfs_{mode}_{clean}_{octant}"


@dataclass
class GtfsCompileResult:
    stops_add_path: Path
    routes_rou_path: Path
    meta_json_path: Path
    trips_in_window: int
    trips_matched: int
    transit_stops_count: int
    service_date_used: str
    date_fallback: bool
    rejections: dict[str, int]


def compile_gtfs_for_sumo(
    gtfs_zip_path: Path,
    net_path: Path,
    work_dir: Path,
    *,
    service_date: str = "2027-01-13",
    window_start: str = "07:30:00",
    duration_sec: int = 3600,
    feed_name: str = "GTFS Static",
    ptstop_path: Optional[Path] = None,
) -> GtfsCompileResult:
    """Compile GTFS static trips inside the SUMO network bbox into stops + duarouter routes + metadata."""
    tools_dir = str(Path(__file__).resolve().parent)
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from sumo_to_sumoviz import lonlat_to_meters

    duarouter = shutil.which("duarouter")
    if not duarouter:
        raise RuntimeError("duarouter binary not found on PATH. Install Eclipse SUMO.")

    if not gtfs_zip_path.is_file():
        raise FileNotFoundError(f"GTFS archive not found: {gtfs_zip_path}")
    if gtfs_zip_path.stat().st_size > MAX_GTFS_ZIP_BYTES:
        raise ValueError(f"GTFS archive exceeds {MAX_GTFS_ZIP_BYTES} byte limit.")

    win_start_sec = parse_gtfs_time_sec(window_start)
    if win_start_sec is None:
        raise ValueError(f"Invalid --gtfs-start time (expected HH:MM:SS): {window_start}")
    dur = max(30, min(7200, int(duration_sec)))
    win_end_sec = win_start_sec + dur

    pt_lanes, origin_lon, origin_lat, coord_mode = extract_pt_lanes(net_path)
    if coord_mode != "wgs84":
        raise ValueError("GTFS transit sync requires a WGS84 SUMO network.")
    if not pt_lanes:
        raise ValueError("SUMO network contains no tram- or bus-permitted lanes.")

    lane_grid = _build_lane_grid(pt_lanes, cell_m=100.0)
    min_x = min(v for l in pt_lanes for v in l.pts[0::2]) - 40.0
    max_x = max(v for l in pt_lanes for v in l.pts[0::2]) + 40.0
    min_y = min(v for l in pt_lanes for v in l.pts[1::2]) - 40.0
    max_y = max(v for l in pt_lanes for v in l.pts[1::2]) + 40.0
    osm_ptstops = parse_osm_ptstops(ptstop_path)

    rejections: dict[str, int] = {
        "singleStopOnly": 0,
        "noStopMatch": 0,
        "disconnectedRoute": 0,
    }

    with zipfile.ZipFile(gtfs_zip_path, "r") as zf:
        _validate_zip_archive(zf)
        required = {"stops.txt", "routes.txt", "trips.txt", "stop_times.txt"}
        missing = required - set(zf.namelist())
        if missing:
            raise ValueError(f"GTFS archive missing required file(s): {sorted(missing)}")

        active_svcs, used_date_str, date_fallback = resolve_active_services(zf, service_date)
        if not active_svcs:
            raise ValueError(f"No active GTFS services found in archive for {service_date}.")

        # 1. Load stops strictly inside network local-meter bbox (+40m margin)
        bbox_stops: dict[str, tuple[str, float, float]] = {}
        with _open_zip_member_bounded(zf, "stops.txt") as fh:
            for r in csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")):  # type: ignore[arg-type]
                sid = r.get("stop_id", "").strip()
                if not sid:
                    continue
                try:
                    lat = float(r.get("stop_lat", ""))
                    lon = float(r.get("stop_lon", ""))
                except ValueError:
                    continue
                if not (math.isfinite(lat) and math.isfinite(lon)):
                    continue
                dx, dy = lonlat_to_meters(lon, lat, origin_lon, origin_lat)
                if min_x <= dx <= max_x and min_y <= dy <= max_y:
                    bbox_stops[sid] = (r.get("stop_name", sid).strip() or sid, dx, dy)

        # 2. Load surface PT routes
        routes_meta: dict[str, tuple[str, PtMode]] = {}
        with _open_zip_member_bounded(zf, "routes.txt") as fh:
            for r in csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")):  # type: ignore[arg-type]
                rid = r.get("route_id", "").strip()
                mode = classify_gtfs_mode(r.get("route_type", ""))
                if rid and mode is not None:
                    short_name = (r.get("route_short_name") or r.get("route_long_name") or rid).strip()
                    routes_meta[rid] = (short_name, mode)

        # 3. Filter active trips on surface PT routes
        trips_meta: dict[str, tuple[str, PtMode, str]] = {}
        with _open_zip_member_bounded(zf, "trips.txt") as fh:
            for r in csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")):  # type: ignore[arg-type]
                if r.get("service_id", "").strip() not in active_svcs:
                    continue
                rid = r.get("route_id", "").strip()
                rm = routes_meta.get(rid)
                if rm is None:
                    continue
                tid = r.get("trip_id", "").strip()
                if tid:
                    trips_meta[tid] = (rm[0], rm[1], r.get("shape_id", "").strip())

        # 4. Stream stop_times.txt keeping stops inside bbox intersecting simulation window
        trip_stops: dict[str, list[tuple[int, str, int, int]]] = {}
        with _open_zip_member_bounded(zf, "stop_times.txt") as fh:
            for r in csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")):  # type: ignore[arg-type]
                tid = r.get("trip_id", "").strip()
                if tid not in trips_meta:
                    continue
                sid = r.get("stop_id", "").strip()
                if sid not in bbox_stops:
                    continue
                arr = parse_gtfs_time_sec(r.get("arrival_time", ""))
                dep = parse_gtfs_time_sec(r.get("departure_time", ""))
                if arr is None and dep is None:
                    continue
                arr_s = arr if arr is not None else dep  # type: ignore[assignment]
                dep_s = dep if dep is not None else arr_s
                if arr_s < win_start_sec or arr_s > win_end_sec:
                    continue
                try:
                    seq = int(r.get("stop_sequence", "0"))
                except ValueError:
                    seq = 0
                trip_stops.setdefault(tid, []).append((seq, sid, arr_s, dep_s))

        # Keep only multi-stop trips inside the bbox
        candidate_trips: list[tuple[str, str, PtMode, str, list[tuple[int, str, int, int]]]] = []
        needed_shapes: set[str] = set()
        for tid, st_list in trip_stops.items():
            st_list.sort(key=lambda item: item[0])
            if len(st_list) < 2:
                rejections["singleStopOnly"] += 1
                continue
            line_name, mode, shape_id = trips_meta[tid]
            candidate_trips.append((tid, line_name, mode, shape_id, st_list))
            if shape_id:
                needed_shapes.add(shape_id)

        # 5. Stream shapes.txt ONLY for needed shape_ids to obtain accurate directional tangents
        shapes_xy: dict[str, list[tuple[int, float, float]]] = {}
        if needed_shapes and "shapes.txt" in zf.namelist():
            with _open_zip_member_bounded(zf, "shapes.txt") as fh:
                for r in csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")):  # type: ignore[arg-type]
                    shid = r.get("shape_id", "").strip()
                    if shid not in needed_shapes:
                        continue
                    try:
                        seq = int(r.get("shape_pt_sequence", "0"))
                        lat = float(r.get("shape_pt_lat", ""))
                        lon = float(r.get("shape_pt_lon", ""))
                    except ValueError:
                        continue
                    if not (math.isfinite(lat) and math.isfinite(lon)):
                        continue
                    dx, dy = lonlat_to_meters(lon, lat, origin_lon, origin_lat)
                    shapes_xy.setdefault(shid, []).append((seq, dx, dy))
        sorted_shapes: dict[str, list[tuple[float, float]]] = {}
        for shid, pts_raw in shapes_xy.items():
            pts_raw.sort(key=lambda item: item[0])
            sorted_shapes[shid] = [(dx, dy) for _, dx, dy in pts_raw]

    # 6. Snap stops directionally & build deduplicated <busStop> definitions + raw trips
    stop_snap_cache: dict[tuple[str, PtMode, int], Optional[tuple[PtLaneInfo, float, float, float]]] = {}
    used_bus_stops: dict[str, dict[str, object]] = {}
    raw_trip_entries: list[tuple[float, str, PtMode, str, list[dict[str, object]]]] = []

    for idx, (_tid, line_name, mode, shape_id, st_list) in enumerate(candidate_trips):
        shape_pts = sorted_shapes.get(shape_id, [])
        snapped_seq: list[dict[str, object]] = []
        for s_idx, (_seq, sid, arr_s, dep_s) in enumerate(st_list):
            sname, sx, sy = bbox_stops[sid]
            tangent = _nearest_shape_tangent(sx, sy, shape_pts) if shape_pts else None
            if tangent is None:
                if s_idx + 1 < len(st_list):
                    _, nsid, _, _ = st_list[s_idx + 1]
                    _, nx, ny = bbox_stops[nsid]
                    dx, dy = nx - sx, ny - sy
                else:
                    _, psid, _, _ = st_list[s_idx - 1]
                    _, px, py = bbox_stops[psid]
                    dx, dy = sx - px, sy - py
                dlen = math.hypot(dx, dy)
                if dlen < 1e-4:
                    continue
                tangent = (dx / dlen, dy / dlen)
            ux, uy = tangent
            octant = _dir_octant(ux, uy)
            ckey = (sid, mode, octant)
            if ckey not in stop_snap_cache:
                stop_snap_cache[ckey] = snap_stop_to_lane(
                    sx, sy, ux, uy, mode, pt_lanes, osm_ptstops, lane_grid=lane_grid
                )
            snapped = stop_snap_cache[ckey]
            if snapped is None:
                continue
            lane, start_pos, end_pos, dist_m = snapped
            bs_id = _make_bus_stop_id(mode, sid, octant)
            # Avoid duplicate/backwards stop positions on the same edge
            if snapped_seq and snapped_seq[-1]["edge_id"] == lane.edge_id:
                if end_pos <= float(snapped_seq[-1]["end_pos"]):  # type: ignore[arg-type]
                    continue
                if bs_id == snapped_seq[-1]["bus_stop"]:
                    continue
            if bs_id not in used_bus_stops:
                used_bus_stops[bs_id] = {
                    "id": bs_id,
                    "name": sname,
                    "lane_id": lane.lane_id,
                    "edge_id": lane.edge_id,
                    "start_pos": start_pos,
                    "end_pos": end_pos,
                    "dx": round(sx, 2),
                    "dy": round(sy, 2),
                    "mode": mode,
                    "snap_dist_m": dist_m,
                }
            arr_rel = max(0.0, float(arr_s - win_start_sec))
            dep_rel = max(arr_rel, float(dep_s - win_start_sec))
            dwell = max(10.0, min(60.0, dep_rel - arr_rel))
            until_rel = max(arr_rel + dwell, dep_rel)
            if snapped_seq:
                prev_until = float(snapped_seq[-1]["until_rel"])  # type: ignore[arg-type]
                if until_rel <= prev_until:
                    until_rel = max(arr_rel + dwell, prev_until + dwell)
            snapped_seq.append({
                "bus_stop": bs_id,
                "edge_id": lane.edge_id,
                "end_pos": end_pos,
                "arr_rel": arr_rel,
                "until_rel": until_rel,
                "dwell": dwell,
            })

        if len(snapped_seq) < 2:
            rejections["noStopMatch"] += 1
            continue

        # Spawn slightly ahead of the first scheduled arrival inside the window
        first_arr = float(snapped_seq[0]["arr_rel"])  # type: ignore[arg-type]
        depart_sec = max(0.0, first_arr - 8.0)
        if depart_sec >= dur - 10.0:
            continue
        veh_id = f"gtfs_{mode}_{_sanitize_id(line_name, 10)}_{idx}"
        raw_trip_entries.append((depart_sec, veh_id, mode, line_name, snapped_seq))

    raw_trip_entries.sort(key=lambda item: (item[0], item[1]))

    work_dir.mkdir(parents=True, exist_ok=True)
    stops_add_path = work_dir / "gtfs_pt_stops.add.xml"
    raw_trips_path = work_dir / "gtfs_pt_trips_raw.xml"
    routes_rou_path = work_dir / "gtfs_pt_routes.rou.xml"
    meta_json_path = work_dir / "gtfs_schedule_meta.json"
    duarouter_vtypes_tmp = work_dir / "gtfs_duarouter_vtypes.tmp.xml"

    stop_lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<additional>"]
    for bs_id in sorted(used_bus_stops):
        b = used_bus_stops[bs_id]
        stop_lines.append(
            f'  <busStop id={quoteattr(bs_id)} lane={quoteattr(str(b["lane_id"]))} '
            f'startPos="{float(b["start_pos"]):.2f}" endPos="{float(b["end_pos"]):.2f}" '
            f'name={quoteattr(str(b["name"]))} friendlyPos="true"/>'
        )
    stop_lines.extend(["</additional>", ""])
    stops_add_path.write_text("\n".join(stop_lines), encoding="utf-8")

    vtypes_add = work_dir / "gtfs_vtypes_tmp.add.xml"
    vtypes_add.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<additional>
  <vType id="bus" vClass="bus" length="12.0" minGap="3.0" maxSpeed="11.1" accel="1.5" decel="3.5" sigma="0.4"/>
  <vType id="tram" vClass="tram" length="24.0" minGap="3.0" maxSpeed="13.89" accel="1.2" decel="2.5" sigma="0.15"/>
</additional>
""",
        encoding="utf-8",
    )

    trip_lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<routes>"]
    scheduled_events: dict[tuple[str, str, int], dict[str, object]] = {}
    for depart_sec, veh_id, mode, line_name, seq in raw_trip_entries:
        from_edge = str(seq[0]["edge_id"])
        to_edge = str(seq[-1]["edge_id"])
        # Preserve intermediate stop edges including mid-loop revisits to endpoints, deduplicating only consecutive repeats
        via_edges: list[str] = []
        for s in seq[1:-1]:
            e = str(s["edge_id"])
            if not via_edges or via_edges[-1] != e:
                via_edges.append(e)
        if via_edges and via_edges[0] == from_edge:
            via_edges = via_edges[1:]
        if via_edges and via_edges[-1] == to_edge:
            via_edges = via_edges[:-1]
        via_attr = f' via={quoteattr(" ".join(via_edges))}' if via_edges else ""
        trip_lines.append(
            f'  <trip id={quoteattr(veh_id)} type={quoteattr(mode)} depart="{depart_sec:.1f}" '
            f'departLane="best" departPos="base" departSpeed="0" '
            f'from={quoteattr(from_edge)} to={quoteattr(to_edge)}{via_attr}>'
        )
        visit_counts: dict[str, int] = {}
        for st in seq:
            bs_id = str(st["bus_stop"])
            v_idx = visit_counts.get(bs_id, 0)
            visit_counts[bs_id] = v_idx + 1
            arr_rel = float(st["arr_rel"])  # type: ignore[arg-type]
            until_rel = float(st["until_rel"])  # type: ignore[arg-type]
            dwell = float(st["dwell"])  # type: ignore[arg-type]
            trip_lines.append(
                f'    <stop busStop={quoteattr(bs_id)} arrival="{arr_rel:.1f}" until="{until_rel:.1f}" duration="{dwell:.1f}"/>'
            )
            scheduled_events[(veh_id, bs_id, v_idx)] = {
                "vehId": veh_id,
                "busStop": bs_id,
                "visitIdx": v_idx,
                "mode": mode,
                "line": line_name,
                "schedArrivalSec": round(arr_rel, 1),
                "schedUntilSec": round(until_rel, 1),
            }
        trip_lines.append("  </trip>")
    trip_lines.extend(["</routes>", ""])
    raw_trips_path.write_text("\n".join(trip_lines), encoding="utf-8")

    # 7. Compile valid connected routes via duarouter (drops disconnected trips cleanly);
    # --vtype-output isolates <vType> defs so they never collide with vtypes.add.xml in SUMO.
    cmd = [
        duarouter,
        "--net-file", str(net_path),
        "--route-files", str(raw_trips_path),
        "--additional-files", f"{vtypes_add},{stops_add_path}",
        "--output-file", str(routes_rou_path),
        "--vtype-output", str(duarouter_vtypes_tmp),
        "--ignore-errors", "true",
        "--repair", "true",
        "--remove-loops", "true",
        "--no-step-log", "true",
        "--no-warnings", "true",
    ]
    proc = subprocess.run(cmd, cwd=str(work_dir), text=True, capture_output=True, timeout=180)
    if not routes_rou_path.is_file():
        tail = (proc.stderr or proc.stdout or "duarouter failed").strip().splitlines()[-1]
        raise RuntimeError(f"duarouter failed to produce GTFS routes: {tail}")

    surviving_veh_stops = _parse_surviving_route_stops(routes_rou_path)
    rejections["disconnectedRoute"] = max(0, len(raw_trip_entries) - len(surviving_veh_stops))

    surviving_events: list[dict[str, object]] = []
    for vid, bs_list in surviving_veh_stops.items():
        v_counts: dict[str, int] = {}
        for bs_id in bs_list:
            v_idx = v_counts.get(bs_id, 0)
            v_counts[bs_id] = v_idx + 1
            ev = scheduled_events.get((vid, bs_id, v_idx))
            if ev is not None:
                surviving_events.append(ev)

    surviving_stops = {str(ev["busStop"]) for ev in surviving_events}
    surviving_snap_dists = [
        float(used_bus_stops[bs_id]["snap_dist_m"])  # type: ignore[arg-type]
        for bs_id in surviving_stops
        if bs_id in used_bus_stops
    ]
    transit_stops_out = [
        {
            "id": str(b["id"]),
            "name": str(b["name"]),
            "dx": float(b["dx"]),  # type: ignore[arg-type]
            "dy": float(b["dy"]),  # type: ignore[arg-type]
            "mode": str(b["mode"]),
        }
        for bs_id, b in sorted(used_bus_stops.items())
        if bs_id in surviving_stops
    ][:MAX_TRANSIT_STOPS_UI]

    formatted_date = f"{used_date_str[:4]}-{used_date_str[4:6]}-{used_date_str[6:8]}"
    meta_obj: dict[str, object] = {
        "schemaVersion": 1,
        "source": "gtfs-static",
        "feedName": feed_name,
        "serviceDate": formatted_date,
        "dateFallback": date_fallback,
        "windowStart": format_sec_hhmm(win_start_sec),
        "windowEnd": format_sec_hhmm(win_end_sec),
        "tripsInWindow": len(candidate_trips),
        "tripsMatched": len(surviving_veh_stops),
        "tripsRejected": rejections,
        "meanStopSnapDistM": round(sum(surviving_snap_dists) / len(surviving_snap_dists), 2) if surviving_snap_dists else 0.0,
        "transitStops": transit_stops_out,
        "scheduledEvents": surviving_events,
    }
    meta_json_path.write_text(json.dumps(meta_obj, separators=(",", ":")), encoding="utf-8")

    return GtfsCompileResult(
        stops_add_path=stops_add_path,
        routes_rou_path=routes_rou_path,
        meta_json_path=meta_json_path,
        trips_in_window=len(candidate_trips),
        trips_matched=len(surviving_veh_stops),
        transit_stops_count=len(transit_stops_out),
        service_date_used=formatted_date,
        date_fallback=date_fallback,
        rejections=rejections,
    )


def _otp_pct(vals: list[float]) -> float:
    if not vals:
        return 0.0
    ok = sum(1 for d in vals if DEFAULT_OTP_EARLY_SEC <= d <= DEFAULT_OTP_LATE_SEC)
    return round((ok / len(vals)) * 100.0, 1)


def _load_stop_observations(
    stop_output_xml: Path,
    sched_map: dict[tuple[str, str, int], dict[str, object]],
    warmup_sec: float,
) -> dict[tuple[str, str, int], tuple[float, float]]:
    """Return `{(vehId, busStop, visitIdx): (delay_sec, ended_sec)}` for post-warmup events."""
    if not stop_output_xml.is_file():
        raise FileNotFoundError(f"SUMO --stop-output XML not found: {stop_output_xml}")

    tools_dir = str(Path(__file__).resolve().parent)
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from sumo_to_sumoviz import _open_xml_safe

    obs: dict[tuple[str, str, int], tuple[float, float]] = {}
    visit_counts: dict[tuple[str, str], int] = {}
    raw_fh, safe_stream = _open_xml_safe(stop_output_xml)
    try:
        root: Optional[ET.Element] = None
        for event, elem in ET.iterparse(safe_stream, events=("start", "end")):
            if root is None and event == "start":
                root = elem
            if event != "end":
                continue
            if elem.tag.rsplit("}", 1)[-1] == "stopinfo":
                vid = elem.attrib.get("id", "")
                bs = elem.attrib.get("busStop", "")
                v_idx = visit_counts.get((vid, bs), 0)
                visit_counts[(vid, bs)] = v_idx + 1
                key = (vid, bs, v_idx)
                ev = sched_map.get(key)
                if ev is not None:
                    try:
                        started = float(elem.attrib.get("started", ""))
                        ended = float(elem.attrib.get("ended", str(started)))
                    except ValueError:
                        elem.clear()
                        if root is not None:
                            root.clear()
                        continue
                    sched_arr = float(ev["schedArrivalSec"])  # type: ignore[arg-type]
                    if math.isfinite(started) and math.isfinite(ended) and sched_arr >= warmup_sec:
                        obs[key] = (started - sched_arr, ended)
                if root is not None:
                    root.clear()
            elem.clear()
    finally:
        raw_fh.close()
    return obs


def _build_sched_map(meta: dict[str, object]) -> dict[tuple[str, str, int], dict[str, object]]:
    sched_map: dict[tuple[str, str, int], dict[str, object]] = {}
    fallback_counts: dict[tuple[str, str], int] = {}
    for ev in meta["scheduledEvents"]:  # type: ignore[index]
        if isinstance(ev, dict):
            vid = str(ev.get("vehId", ""))
            bs = str(ev.get("busStop", ""))
            if not vid or not bs:
                continue
            raw_vi = ev.get("visitIdx")
            if isinstance(raw_vi, int) and not isinstance(raw_vi, bool) and raw_vi >= 0:
                v_idx = raw_vi
            else:
                v_idx = fallback_counts.get((vid, bs), 0)
                fallback_counts[(vid, bs)] = v_idx + 1
            sched_map[(vid, bs, v_idx)] = ev
    return sched_map


def evaluate_gtfs_stop_output(
    stop_output_xml: Path,
    schedule_meta_json: Path,
    *,
    warmup_sec: float = 0.0,
    seed_count: int = 1,
) -> tuple[dict[str, object], list[dict[str, object]]]:
    """Evaluate SUMO `--stop-output` XML against scheduled GTFS events (OTP, P50/P90, Headway CV, Bunching)."""
    meta = json.loads(schedule_meta_json.read_text(encoding="utf-8"))
    if not isinstance(meta, dict) or not isinstance(meta.get("scheduledEvents"), list):
        raise ValueError(f"Invalid GTFS schedule metadata JSON: {schedule_meta_json}")

    sched_map = _build_sched_map(meta)
    obs_map = _load_stop_observations(stop_output_xml, sched_map, warmup_sec)

    delays_all: list[float] = []
    by_mode_delays: dict[str, list[float]] = {"tram": [], "bus": []}
    by_mode_trips: dict[str, set[str]] = {"tram": set(), "bus": set()}
    by_line_delays: dict[tuple[str, str], list[float]] = {}
    by_line_trips: dict[tuple[str, str], set[str]] = {}
    stop_line_deps: dict[tuple[str, str], list[tuple[float, float]]] = {}

    for key, (delay, ended) in obs_map.items():
        vid, bs, _ = key
        ev = sched_map[key]
        sched_until = float(ev["schedUntilSec"])  # type: ignore[arg-type]
        mode = str(ev.get("mode", "bus"))
        line = str(ev.get("line", ""))
        delays_all.append(delay)
        if mode in by_mode_delays:
            by_mode_delays[mode].append(delay)
            by_mode_trips[mode].add(vid)
        by_line_delays.setdefault((mode, line), []).append(delay)
        by_line_trips.setdefault((mode, line), set()).add(vid)
        stop_line_deps.setdefault((bs, line), []).append((sched_until, ended))

    delays_sorted = sorted(delays_all)
    hw_cvs: list[float] = []
    bunch_count = 0
    bunch_total = 0
    overtake_count = 0
    for deps in stop_line_deps.values():
        if len(deps) < 3:
            continue
        deps_sched = sorted(deps, key=lambda pair: pair[0])
        deps_act = sorted(pair[1] for pair in deps)
        # Retain zero headways (simultaneous/bunched departures) so bunching never hides CV inflation
        act_hw = [deps_act[i + 1] - deps_act[i] for i in range(len(deps_act) - 1) if deps_act[i + 1] >= deps_act[i]]
        if len(act_hw) >= 2:
            mean_h = sum(act_hw) / len(act_hw)
            if mean_h > 1.0:
                var_h = sum((h - mean_h) ** 2 for h in act_hw) / (len(act_hw) - 1)
                hw_cvs.append(math.sqrt(var_h) / mean_h)
        for i in range(len(deps_sched) - 1):
            h_sched = deps_sched[i + 1][0] - deps_sched[i][0]
            h_act = deps_sched[i + 1][1] - deps_sched[i][1]
            if h_sched >= 60.0:
                bunch_total += 1
                if h_act < BUNCH_RATIO_THRESHOLD * h_sched:
                    bunch_count += 1
                if h_act < 0.0:
                    overtake_count += 1

    by_mode_out: dict[str, dict[str, object]] = {}
    for m in ("tram", "bus"):
        ds = sorted(by_mode_delays[m])
        by_mode_out[m] = {
            "trips": len(by_mode_trips[m]),
            "stopsObserved": len(ds),
            "onTimePct": _otp_pct(ds),
            "delayP50Sec": round(_percentile(ds, 50.0), 1),
            "delayP90Sec": round(_percentile(ds, 90.0), 1),
        }

    lines_list: list[dict[str, object]] = []
    for (mode, line), ds in by_line_delays.items():
        ds_s = sorted(ds)
        lines_list.append({
            "line": line,
            "mode": mode,
            "trips": len(by_line_trips[(mode, line)]),
            "stopsObserved": len(ds_s),
            "onTimePct": _otp_pct(ds_s),
            "delayP50Sec": round(_percentile(ds_s, 50.0), 1),
        })
    lines_list.sort(key=lambda item: (-int(item["trips"]), -int(item["stopsObserved"]), str(item["line"])))  # type: ignore[arg-type]

    transit_stops_raw = meta.get("transitStops", [])
    transit_stops_out: list[dict[str, object]] = (
        transit_stops_raw if isinstance(transit_stops_raw, list) else []
    )[:MAX_TRANSIT_STOPS_UI]

    summary: dict[str, object] = {
        "source": str(meta.get("source", "gtfs-static")),
        "feedName": str(meta.get("feedName", "GTFS Static")),
        "serviceDate": str(meta.get("serviceDate", "")),
        "windowStart": str(meta.get("windowStart", "")),
        "windowEnd": str(meta.get("windowEnd", "")),
        "couplingMode": "sumo_schedule_coupled",
        "tripsInWindow": max(0, int(meta.get("tripsInWindow", 0))),
        "tripsMatched": max(0, int(meta.get("tripsMatched", 0))),
        "tripsRejected": {
            k: max(0, int(v))
            for k, v in (meta.get("tripsRejected", {}) if isinstance(meta.get("tripsRejected"), dict) else {}).items()
        },
        "stopsObserved": len(delays_all),
        "onTimePct": _otp_pct(delays_all),
        "delayP50Sec": round(_percentile(delays_sorted, 50.0), 1),
        "delayP90Sec": round(_percentile(delays_sorted, 90.0), 1),
        "meanDelaySec": round(sum(delays_all) / len(delays_all), 1) if delays_all else 0.0,
        "headwayCvMean": round(sum(hw_cvs) / len(hw_cvs), 3) if hw_cvs else 0.0,
        "bunchingPct": round((bunch_count / bunch_total) * 100.0, 1) if bunch_total > 0 else 0.0,
        "overtakeCount": overtake_count,
        "meanStopSnapDistM": float(meta.get("meanStopSnapDistM", 0.0)) if _is_finite_num(meta.get("meanStopSnapDistM")) else 0.0,
        "byMode": by_mode_out,
        "lines": lines_list[:MAX_LINES_UI],
        "singleSeedWarning": seed_count <= 1,
    }
    return summary, transit_stops_out


def compare_paired_gtfs_stop_outputs(
    base_stop_xml: Path,
    intv_stop_xml: Path,
    schedule_meta_json: Path,
    *,
    warmup_sec: float = 0.0,
) -> dict[str, object]:
    """Compare Base vs Intervention adherence strictly over shared `(vehId, busStop, visitIdx)` events."""
    meta = json.loads(schedule_meta_json.read_text(encoding="utf-8"))
    if not isinstance(meta, dict) or not isinstance(meta.get("scheduledEvents"), list):
        raise ValueError(f"Invalid GTFS schedule metadata JSON: {schedule_meta_json}")
    sched_map = _build_sched_map(meta)
    base_obs = _load_stop_observations(base_stop_xml, sched_map, warmup_sec)
    intv_obs = _load_stop_observations(intv_stop_xml, sched_map, warmup_sec)
    base_keys = set(base_obs)
    intv_keys = set(intv_obs)
    shared = sorted(base_keys & intv_keys)
    b_delays = sorted(base_obs[k][0] for k in shared)
    i_delays = sorted(intv_obs[k][0] for k in shared)
    return {
        "sharedStops": len(shared),
        "baseOnlyStops": len(base_keys - intv_keys),
        "intvOnlyStops": len(intv_keys - base_keys),
        "baseOtpPct": _otp_pct(b_delays),
        "intvOtpPct": _otp_pct(i_delays),
        "baseP50Sec": round(_percentile(b_delays, 50.0), 1),
        "intvP50Sec": round(_percentile(i_delays, 50.0), 1),
        "baseP90Sec": round(_percentile(b_delays, 90.0), 1),
        "intvP90Sec": round(_percentile(i_delays, 90.0), 1),
    }
