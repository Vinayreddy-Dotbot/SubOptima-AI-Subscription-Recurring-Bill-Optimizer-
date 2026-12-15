"""
Zero-API Automatic OTT & App Usage Tracker (`auto_usage_tracker.py`)
No payment/bank APIs needed. Automatically detects how many times you actually used
your OTT, Music, AI/SaaS, Cloud, and Lifestyle subscriptions over the last 30 days via:

1. Local Browser History Auto-Scanner (Chrome, Edge, Brave, Firefox across Windows/macOS/Linux):
   Safely copies locked SQLite `History` / `places.sqlite` files to a temporary buffer, scans
   the past 30 days of OTT/SaaS domains, and groups consecutive tab hits within 45-minute windows
   into 1 genuine usage session.
2. Live Desktop App Process Watcher (`tasklist` on Windows / `ps` on macOS & Linux):
   Automatically detects open desktop apps (Spotify, Netflix App, Adobe CC/Photoshop/Premiere,
   Notion, Figma, Zoom, Steam) without needing external APIs.
3. Real-Time Chrome/Edge Extension Receiver (`127.0.0.1:8503`):
   Receives automatic foreground & audio-playing watch-time heartbeats from the included
   `chrome_ott_tracker_extension/` unpacked browser extension.
4. Official OTT Watch-History Importer (`NetflixViewingHistory.csv` / Spotify / App Usage CSV):
   Counts Smart TV + Phone + Tablet OTT sessions from Netflix's official `Title, Date` CSV export.
"""

import glob
import json
import os
import platform
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse
import pandas as pd

from database import (
    add_subscription,
    bulk_sync_subscription_usage,
    get_connection,
    get_ignored_free_apps,
    get_logged_usage_sessions,
    get_user_subscriptions,
    init_db,
    record_detected_usage_sessions,
)
from ml_utils import analyze_subscriptions_df

# Chromium stores timestamps as microseconds since Jan 1, 1601 UTC
WEBKIT_EPOCH_OFFSET_SECONDS = 11644473600
SESSION_GAP_MINUTES = 45

# Comprehensive Indian OTT, Music, AI/SaaS, Cloud & Lifestyle Catalog
SERVICE_CATALOG: Dict[str, Dict] = {
    "NETFLIX": {
        "display_name": "Netflix",
        "paid_plan_name": "Netflix",
        "has_free_tier": False,
        "category": "OTT",
        "default_price": 649.0,
        "domains": ["netflix.com"],
        "processes": ["netflix", "netflix.exe"],
        "keywords": ["netflix"],
    },
    "PRIME": {
        "display_name": "Amazon Prime Video",
        "paid_plan_name": "Amazon Prime",
        "has_free_tier": True,  # Free shopping / miniTV exists
        "category": "OTT",
        "default_price": 1499.0,
        "default_cycle": "Yearly",
        "domains": ["primevideo.com", "amazon.com/gp/video"],
        "processes": ["primevideo", "prime video.exe"],
        "keywords": ["prime video", "primevideo", "amazon prime", "avod"],
    },
    "HOTSTAR": {
        "display_name": "JioHotstar / Disney+ Hotstar",
        "paid_plan_name": "JioHotstar Super",
        "has_free_tier": True,  # Free ad-supported cricket/shows exist
        "category": "OTT",
        "default_price": 899.0,
        "default_cycle": "Yearly",
        "domains": ["hotstar.com", "jiocinema.com", "jiohotstar.com"],
        "processes": ["hotstar"],
        "keywords": ["hotstar", "jiocinema", "jiohotstar"],
    },
    "SONYLIV": {
        "display_name": "SonyLIV",
        "paid_plan_name": "SonyLIV Premium",
        "has_free_tier": True,
        "category": "OTT",
        "default_price": 299.0,
        "domains": ["sonyliv.com"],
        "processes": [],
        "keywords": ["sonyliv", "sony liv"],
    },
    "ZEE5": {
        "display_name": "ZEE5",
        "paid_plan_name": "ZEE5 Premium",
        "has_free_tier": True,
        "category": "OTT",
        "default_price": 899.0,
        "default_cycle": "Yearly",
        "domains": ["zee5.com"],
        "processes": [],
        "keywords": ["zee5"],
    },
    "SPOTIFY": {
        "display_name": "Spotify",
        "paid_plan_name": "Spotify Premium",
        "has_free_tier": True,  # Free ad-supported Spotify is super common
        "category": "OTT",
        "default_price": 119.0,
        "domains": ["open.spotify.com", "spotify.com/collection"],
        "processes": ["spotify", "spotify.exe"],
        "keywords": ["spotify"],
    },
    "YOUTUBE": {
        "display_name": "YouTube",
        "paid_plan_name": "YouTube Premium",
        "has_free_tier": True,  # Almost everyone uses YouTube Free unless subscribed
        "category": "OTT",
        "default_price": 149.0,
        "domains": ["youtube.com/watch", "music.youtube.com", "youtu.be"],
        "processes": ["youtube music"],
        "keywords": ["youtube"],
    },
    "CHATGPT": {
        "display_name": "ChatGPT",
        "paid_plan_name": "ChatGPT Plus",
        "has_free_tier": True,  # Free tier is widely used by students
        "category": "SaaS/Cloud",
        "default_price": 1950.0,
        "domains": ["chatgpt.com", "chat.openai.com"],
        "processes": ["chatgpt", "chatgpt.exe"],
        "keywords": ["chatgpt", "openai"],
    },
    "CLAUDE": {
        "display_name": "Claude AI",
        "paid_plan_name": "Claude Pro",
        "has_free_tier": True,
        "category": "SaaS/Cloud",
        "default_price": 1950.0,
        "domains": ["claude.ai"],
        "processes": ["claude", "claude.exe"],
        "keywords": ["claude"],
    },
    "ADOBE": {
        "display_name": "Adobe Creative Cloud",
        "paid_plan_name": "Adobe Creative Cloud",
        "has_free_tier": True,  # Free Acrobat Reader / Adobe Express exists
        "category": "SaaS/Cloud",
        "default_price": 1675.0,
        "domains": ["lightroom.adobe.com", "creativecloud.adobe.com"],
        "processes": ["photoshop", "photoshop.exe", "illustrator.exe", "premiere", "creative cloud.exe"],
        "keywords": ["adobe", "creative cloud", "photoshop"],
    },
    "CANVA": {
        "display_name": "Canva",
        "paid_plan_name": "Canva Pro",
        "has_free_tier": True,  # Free Canva is heavily used by college students!
        "category": "SaaS/Cloud",
        "default_price": 499.0,
        "domains": ["canva.com"],
        "processes": ["canva", "canva.exe"],
        "keywords": ["canva"],
    },
    "ICLOUD": {
        "display_name": "iCloud",
        "paid_plan_name": "iCloud+ 200GB",
        "has_free_tier": True,
        "category": "SaaS/Cloud",
        "default_price": 219.0,
        "domains": ["icloud.com"],
        "processes": ["icloud", "iclouddrive.exe", "icloudphotos.exe"],
        "keywords": ["icloud"],
    },
    "GOOGLE_ONE": {
        "display_name": "Google Drive / Photos",
        "paid_plan_name": "Google One 100GB",
        "has_free_tier": True,  # Free 15GB Google account
        "category": "SaaS/Cloud",
        "default_price": 130.0,
        "domains": ["drive.google.com", "photos.google.com", "one.google.com"],
        "processes": ["googledrivefs.exe", "google drive"],
        "keywords": ["google one", "google drive"],
    },
    "FIGMA": {
        "display_name": "Figma",
        "paid_plan_name": "Figma Pro",
        "has_free_tier": True,
        "category": "SaaS/Cloud",
        "default_price": 1250.0,
        "domains": ["figma.com"],
        "processes": ["figma", "figma.exe"],
        "keywords": ["figma"],
    },
    "NOTION": {
        "display_name": "Notion",
        "paid_plan_name": "Notion Plus",
        "has_free_tier": True,
        "category": "SaaS/Cloud",
        "default_price": 850.0,
        "domains": ["notion.so"],
        "processes": ["notion", "notion.exe"],
        "keywords": ["notion"],
    },
    "CULT": {
        "display_name": "Cult.fit",
        "paid_plan_name": "Cult.fit Elite Gym",
        "has_free_tier": True,
        "category": "Fitness",
        "default_price": 4500.0,
        "default_cycle": "Quarterly",
        "domains": ["cult.fit"],
        "processes": [],
        "keywords": ["cult.fit", "cultfit", "cult"],
    },
    "SWIGGY": {
        "display_name": "Swiggy",
        "paid_plan_name": "Swiggy One",
        "has_free_tier": True,
        "category": "Food/Lifestyle",
        "default_price": 349.0,
        "default_cycle": "Quarterly",
        "domains": ["swiggy.com"],
        "processes": [],
        "keywords": ["swiggy"],
    },
    "ZOMATO": {
        "display_name": "Zomato",
        "paid_plan_name": "Zomato Gold",
        "has_free_tier": True,
        "category": "Food/Lifestyle",
        "default_price": 199.0,
        "default_cycle": "Quarterly",
        "domains": ["zomato.com"],
        "processes": [],
        "keywords": ["zomato"],
    },
}

def match_url_to_service(url: str) -> Optional[str]:
    """Maps a browser URL to its canonical OTT / SaaS subscription key."""
    if not url:
        return None
    u_low = url.lower()
    # Ignore generic login/help/unsubscribe pages that aren't real product usage
    if any(skip in u_low for skip in ["/logout", "/unsubscribe", "/help", "/privacy", "/terms"]):
        return None
    for key, meta in SERVICE_CATALOG.items():
        for dom in meta["domains"]:
            if dom in u_low:
                return key
    return None


def match_subscription_name_to_key(service_name: str) -> Optional[str]:
    """Maps a user's SQLite subscription row name (e.g. 'Netflix Premium 4K') to canonical key."""
    s_low = (service_name or "").lower()
    for key, meta in SERVICE_CATALOG.items():
        if any(kw in s_low for kw in meta["keywords"]):
            return key
    return None


def make_session_bucket(dt: datetime) -> str:
    """Buckets timestamps into 45-minute slots for clean deduplication across repeat scans."""
    total_minutes = int(dt.timestamp() // 60)
    slot = total_minutes // SESSION_GAP_MINUTES
    return f"slot_{slot}"


def discover_installed_browser_history_paths() -> List[Tuple[str, str]]:
    """
    Discovers installed Chromium (Chrome, Edge, Brave) & Firefox SQLite history databases
    across Windows, macOS, and Linux, including Default and Profile 1..N folders.
    """
    sys_name = platform.system()
    home = os.path.expanduser("~")
    candidates: List[Tuple[str, str]] = []

    if sys_name == "Windows":
        local_app = os.environ.get("LOCALAPPDATA", os.path.join(home, "AppData", "Local"))
        roaming_app = os.environ.get("APPDATA", os.path.join(home, "AppData", "Roaming"))
        chromium_roots = [
            ("Google Chrome", os.path.join(local_app, "Google", "Chrome", "User Data")),
            ("Microsoft Edge", os.path.join(local_app, "Microsoft", "Edge", "User Data")),
            ("Brave Browser", os.path.join(local_app, "BraveSoftware", "Brave-Browser", "User Data")),
        ]
        ff_glob = os.path.join(roaming_app, "Mozilla", "Firefox", "Profiles", "*", "places.sqlite")
    elif sys_name == "Darwin":
        app_sup = os.path.join(home, "Library", "Application Support")
        chromium_roots = [
            ("Google Chrome", os.path.join(app_sup, "Google", "Chrome")),
            ("Microsoft Edge", os.path.join(app_sup, "Microsoft Edge")),
            ("Brave Browser", os.path.join(app_sup, "BraveSoftware", "Brave-Browser")),
        ]
        ff_glob = os.path.join(app_sup, "Firefox", "Profiles", "*", "places.sqlite")
    else:
        cfg = os.path.join(home, ".config")
        chromium_roots = [
            ("Google Chrome", os.path.join(cfg, "google-chrome")),
            ("Chromium", os.path.join(cfg, "chromium")),
            ("Microsoft Edge", os.path.join(cfg, "microsoft-edge")),
            ("Brave Browser", os.path.join(cfg, "BraveSoftware", "Brave-Browser")),
        ]
        ff_glob = os.path.join(home, ".mozilla", "firefox", "*", "places.sqlite")

    for browser_label, root_dir in chromium_roots:
        if os.path.isdir(root_dir):
            for prof_pattern in ["Default", "Profile *"]:
                for hist_file in glob.glob(os.path.join(root_dir, prof_pattern, "History")):
                    if os.path.isfile(hist_file):
                        prof_name = os.path.basename(os.path.dirname(hist_file))
                        candidates.append((f"{browser_label} ({prof_name})", hist_file))

    for ff_file in glob.glob(ff_glob):
        if os.path.isfile(ff_file):
            prof_name = os.path.basename(os.path.dirname(ff_file))
            candidates.append((f"Mozilla Firefox ({prof_name})", ff_file))

    return candidates


def parse_sqlite_browser_history_file(
    sqlite_path: str, source_label: str = "Chrome History", lookback_days: int = 30
) -> List[Dict]:
    """
    Safely copies a Chromium `History` or Firefox `places.sqlite` database to a temp file
    (preventing file-lock errors while browser is open) and extracts 45-min deduplicated OTT/App sessions.
    """
    if not os.path.exists(sqlite_path):
        return []
    cutoff_dt = datetime.now() - timedelta(days=lookback_days)
    raw_hits: List[Tuple[str, datetime, float, str]] = []
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".sqlite")
    os.close(tmp_fd)
    try:
        shutil.copy2(sqlite_path, tmp_path)
        conn = sqlite3.connect(tmp_path)
        cur = conn.cursor()
        tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        # Case 1: Chromium SQLite Schema (`urls` + `visits`)
        if "urls" in tables and "visits" in tables:
            webkit_cutoff = int((cutoff_dt.timestamp() + WEBKIT_EPOCH_OFFSET_SECONDS) * 1_000_000)
            query = """
                SELECT u.url, u.title, v.visit_time, v.visit_duration
                FROM visits v
                JOIN urls u ON v.url = u.id
                WHERE v.visit_time >= ?
                ORDER BY v.visit_time ASC
            """
            for url, title, v_time, v_dur in cur.execute(query, (webkit_cutoff,)).fetchall():
                s_key = match_url_to_service(url)
                if not s_key:
                    continue
                unix_ts = (float(v_time) / 1_000_000.0) - WEBKIT_EPOCH_OFFSET_SECONDS
                if unix_ts <= 0:
                    continue
                dt = datetime.fromtimestamp(unix_ts)
                dur_min = round(max(float(v_dur or 0) / 60_000_000.0, 2.0), 1)
                raw_hits.append((s_key, dt, dur_min, str(title or url)))
        elif "urls" in tables:
            # Fallback if visits table is pruned
            webkit_cutoff = int((cutoff_dt.timestamp() + WEBKIT_EPOCH_OFFSET_SECONDS) * 1_000_000)
            for url, title, last_vt in cur.execute(
                "SELECT url, title, last_visit_time FROM urls WHERE last_visit_time >= ?", (webkit_cutoff,)
            ).fetchall():
                s_key = match_url_to_service(url)
                if s_key:
                    unix_ts = (float(last_vt) / 1_000_000.0) - WEBKIT_EPOCH_OFFSET_SECONDS
                    if unix_ts > 0:
                        raw_hits.append((s_key, datetime.fromtimestamp(unix_ts), 15.0, str(title or url)))
        # Case 2: Mozilla Firefox SQLite Schema (`moz_places` + `moz_historyvisits`)
        elif "moz_places" in tables and "moz_historyvisits" in tables:
            ff_cutoff = int(cutoff_dt.timestamp() * 1_000_000)
            query = """
                SELECT p.url, p.title, hv.visit_date
                FROM moz_historyvisits hv
                JOIN moz_places p ON hv.place_id = p.id
                WHERE hv.visit_date >= ?
                ORDER BY hv.visit_date ASC
            """
            for url, title, v_date in cur.execute(query, (ff_cutoff,)).fetchall():
                s_key = match_url_to_service(url)
                if s_key:
                    dt = datetime.fromtimestamp(float(v_date) / 1_000_000.0)
                    raw_hits.append((s_key, dt, 15.0, str(title or url)))
        conn.close()
    except Exception:
        pass
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    return _cluster_hits_into_sessions(raw_hits, source_label)


def _cluster_hits_into_sessions(
    raw_hits: List[Tuple[str, datetime, float, str]], source_label: str
) -> List[Dict]:
    """
    Groups consecutive page hits per OTT/App within 45-minute windows into 1 true usage session.
    Prevents 10 episode clicks in one evening from inflating monthly usage counts.
    """
    if not raw_hits:
        return []

    by_service: Dict[str, List[Tuple[datetime, float, str]]] = {}
    for s_key, dt, dur_min, title in raw_hits:
        by_service.setdefault(s_key, []).append((dt, dur_min, title))

    sessions: List[Dict] = []
    for s_key, items in by_service.items():
        items.sort(key=lambda x: x[0])
        curr_start, curr_last, curr_dur, curr_title = items[0][0], items[0][0], items[0][1], items[0][2]

        for dt, dur_min, title in items[1:]:
            gap_mins = (dt - curr_last).total_seconds() / 60.0
            if gap_mins <= SESSION_GAP_MINUTES:
                span_mins = max((dt - curr_start).total_seconds() / 60.0, curr_dur + min(dur_min, 15.0))
                curr_dur = round(min(span_mins, 240.0), 1)
                curr_last = dt
                if len(title) > len(curr_title) and "http" not in title.lower():
                    curr_title = title
            else:
                sessions.append(
                    {
                        "canonical_key": s_key,
                        "service_label": SERVICE_CATALOG[s_key]["display_name"],
                        "source_channel": source_label,
                        "session_bucket": make_session_bucket(curr_start),
                        "session_timestamp": curr_start.strftime("%Y-%m-%d %H:%M:%S"),
                        "duration_minutes": max(round(curr_dur, 1), 5.0),
                        "activity_title": curr_title,
                    }
                )
                curr_start, curr_last, curr_dur, curr_title = dt, dt, dur_min, title

        sessions.append(
            {
                "canonical_key": s_key,
                "service_label": SERVICE_CATALOG[s_key]["display_name"],
                "source_channel": source_label,
                "session_bucket": make_session_bucket(curr_start),
                "session_timestamp": curr_start.strftime("%Y-%m-%d %H:%M:%S"),
                "duration_minutes": max(round(curr_dur, 1), 5.0),
                "activity_title": curr_title,
            }
        )

    return sessions


def scan_local_browsers_30d(lookback_days: int = 30) -> Tuple[List[Dict], List[str]]:
    """Automatically scans all installed browsers on the user's laptop for OTT/App sessions."""
    discovered = discover_installed_browser_history_paths()
    all_sessions: List[Dict] = []
    scanned_browsers: List[str] = []

    for label, path in discovered:
        scanned_browsers.append(label)
        sess = parse_sqlite_browser_history_file(path, source_label=label, lookback_days=lookback_days)
        all_sessions.extend(sess)

    return all_sessions, scanned_browsers


def scan_running_desktop_apps() -> List[Dict]:
    """
    Inspects active OS processes (`tasklist` on Windows, `ps` on macOS/Linux) to detect
    open desktop apps like Spotify.exe, Netflix, Photoshop, Notion, Figma, or ChatGPT Desktop.
    """
    sys_name = platform.system()
    proc_names_lower = set()
    try:
        if sys_name == "Windows":
            out = subprocess.check_output(["tasklist", "/FO", "CSV", "/NH"], text=True, timeout=4, stderr=subprocess.DEVNULL)
            for line in out.splitlines():
                parts = line.strip().strip('"').split('","')
                if parts:
                    proc_names_lower.add(parts[0].lower())
        else:
            out = subprocess.check_output(["ps", "-eo", "comm"], text=True, timeout=4, stderr=subprocess.DEVNULL)
            for line in out.splitlines():
                proc_names_lower.add(os.path.basename(line.strip()).lower())
    except Exception:
        return []

    now = datetime.now()
    detected_sessions: List[Dict] = []
    for s_key, meta in SERVICE_CATALOG.items():
        for target_proc in meta["processes"]:
            tp = target_proc.lower().replace(".exe", "")
            if any(tp == p.replace(".exe", "") or tp in p for p in proc_names_lower):
                detected_sessions.append(
                    {
                        "canonical_key": s_key,
                        "service_label": meta["display_name"],
                        "source_channel": f"Live Desktop App ({target_proc})",
                        "session_bucket": make_session_bucket(now),
                        "session_timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
                        "duration_minutes": 25.0,
                        "activity_title": f"Active Desktop Process: {meta['display_name']}",
                    }
                )
                break
    return detected_sessions


def parse_ott_watch_history_csv(df: pd.DataFrame, default_ott_key: str = "NETFLIX", lookback_days: int = 30) -> List[Dict]:
    """
    Parses official OTT Viewing Activity CSVs (such as `NetflixViewingHistory.csv` with `Title, Date`,
    which captures Smart TV, Mobile App, Tablet, and Web watches!), Spotify history, or Browser CSV exports.
    """
    if df.empty:
        return []

    cols_low = {c.lower().strip(): c for c in df.columns}
    cutoff_dt = datetime.now() - timedelta(days=lookback_days)
    raw_hits: List[Tuple[str, datetime, float, str]] = []

    # Case 1: Browser URL history CSV (`url`, `visit_time` / `timestamp`, optional `title`)
    if "url" in cols_low:
        u_col = cols_low["url"]
        t_col = cols_low.get("timestamp") or cols_low.get("date") or cols_low.get("visit_time") or cols_low.get("time")
        ttl_col = cols_low.get("title") or u_col
        for _, row in df.iterrows():
            s_key = match_url_to_service(str(row[u_col]))
            if not s_key:
                continue
            dt = pd.to_datetime(row[t_col], errors="coerce") if t_col else datetime.now()
            if pd.isna(dt):
                continue
            dt_py = dt.to_pydatetime().replace(tzinfo=None)
            if dt_py >= cutoff_dt:
                raw_hits.append((s_key, dt_py, 30.0, str(row[ttl_col])))
        return _cluster_hits_into_sessions(raw_hits, "Browser History Export")

    # Case 2: Official Netflix Viewing Activity CSV (`Title`, `Date`) or Prime/Hotstar Watch Log
    if "title" in cols_low and "date" in cols_low:
        title_col = cols_low["title"]
        date_col = cols_low["date"]
        srv_col = cols_low.get("service") or cols_low.get("platform")

        parsed_dates = pd.to_datetime(df[date_col], errors="coerce", dayfirst=False)
        # If dataset is older archival export, shift relative to latest date in file so last 30 days work cleanly
        max_dt = parsed_dates.max()
        shift_delta = timedelta(days=0)
        if pd.notna(max_dt) and max_dt.to_pydatetime().replace(tzinfo=None) < cutoff_dt:
            shift_delta = datetime.now() - max_dt.to_pydatetime().replace(tzinfo=None)

        sessions: List[Dict] = []
        seen_day_service = set()
        for idx, row in df.iterrows():
            dt_val = parsed_dates.iloc[idx]
            if pd.isna(dt_val):
                continue
            dt_py = dt_val.to_pydatetime().replace(tzinfo=None) + shift_delta
            if dt_py < cutoff_dt:
                continue

            s_key = default_ott_key
            if srv_col and pd.notna(row[srv_col]):
                matched = match_subscription_name_to_key(str(row[srv_col]))
                if matched:
                    s_key = matched

            # Netflix ViewingActivity only stores Date (not hour); group multiple episodes on same date as 1 watch session
            day_str = dt_py.strftime("%Y-%m-%d")
            dedup_id = (s_key, day_str)
            ep_count_same_day = int((parsed_dates.dt.strftime("%Y-%m-%d") == dt_val.strftime("%Y-%m-%d")).sum())
            if dedup_id in seen_day_service:
                continue
            seen_day_service.add(dedup_id)

            sessions.append(
                {
                    "canonical_key": s_key,
                    "service_label": SERVICE_CATALOG[s_key]["display_name"],
                    "source_channel": f"Official {SERVICE_CATALOG[s_key]['display_name']} Watch History (TV + Mobile + Web)",
                    "session_bucket": f"watchday_{day_str}",
                    "session_timestamp": f"{day_str} 20:30:00",
                    "duration_minutes": round(min(ep_count_same_day * 42.0, 210.0), 1),
                    "activity_title": f"{row[title_col]}" + (f" (+{ep_count_same_day - 1} more episodes)" if ep_count_same_day > 1 else ""),
                }
            )
        return sessions

    return []


def compute_sync_preview_and_apply(
    user_id: int,
    monthly_income: float,
    auto_apply: bool = False,
    auto_discover_missing_otts: bool = False,
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[int, int]]:
    """
    Aggregates logged 30-day sessions from SQLite `usage_sessions`, filters out user-ignored Free-Tier apps,
    and STRICTLY separates:
      - Paid subscriptions actually present in the user's Subscription Ledger (auto-updating their usage & ML verdicts)
      - Unsubscribed / Free-Tier apps (like Canva Free, YouTube Free, ChatGPT Free) so we NEVER falsely label
        a Free-Tier user as having 'Canva Pro'!
    """
    logged_df = get_logged_usage_sessions(user_id, days=30)
    if logged_df.empty:
        return pd.DataFrame(), pd.DataFrame(), {}

    ignored_keys = set(get_ignored_free_apps(user_id))
    active_subs = get_user_subscriptions(user_id, active_only=True)
    ledger_key_to_subname: Dict[str, str] = {}
    if not active_subs.empty:
        for _, srow in active_subs.iterrows():
            mk = match_subscription_name_to_key(srow["service_name"])
            if mk:
                ledger_key_to_subname[mk] = srow["service_name"]

    agg_rows = []
    for s_key, grp in logged_df.groupby("canonical_key"):
        if s_key in ignored_keys and s_key not in ledger_key_to_subname:
            continue
        cat_meta = SERVICE_CATALOG.get(s_key, {})
        neutral_lbl = cat_meta.get("display_name", grp["service_label"].iloc[0])
        is_in_paid_ledger = s_key in ledger_key_to_subname
        has_free = bool(cat_meta.get("has_free_tier", True))

        if is_in_paid_ledger:
            shown_label = ledger_key_to_subname[s_key]
            tier_status = "Paid Ledger"
        else:
            shown_label = f"{neutral_lbl} (Free Tier)" if has_free else f"{neutral_lbl} (Not in Ledger)"
            tier_status = "Free Tier / Unlinked"

        agg_rows.append(
            {
                "canonical_key": s_key,
                "service_label": shown_label,
                "neutral_name": neutral_lbl,
                "paid_plan_name": cat_meta.get("paid_plan_name", neutral_lbl),
                "default_price": float(cat_meta.get("default_price", 299.0)),
                "default_cycle": cat_meta.get("default_cycle", "Monthly"),
                "category": cat_meta.get("category", "OTT"),
                "has_free_tier": has_free,
                "in_paid_ledger": is_in_paid_ledger,
                "tier_status": tier_status,
                "sessions_30d": int(len(grp)),
                "total_hours_30d": round(float(grp["duration_minutes"].sum()) / 60.0, 1),
                "primary_source": grp["source_channel"].mode().iloc[0],
                "latest_activity": grp["activity_title"].iloc[0],
                "last_used_at": grp["session_timestamp"].max(),
            }
        )

    if not agg_rows:
        return pd.DataFrame(), pd.DataFrame(), {}

    summary_df = pd.DataFrame(agg_rows).sort_values(
        by=["in_paid_ledger", "sessions_30d"], ascending=[False, False]
    ).reset_index(drop=True)

    if active_subs.empty:
        return summary_df, pd.DataFrame(), {}

    before_ml = analyze_subscriptions_df(active_subs, monthly_income)
    usage_lookup = summary_df.set_index("canonical_key", drop=False).to_dict(orient="index")

    after_subs = active_subs.copy()
    usage_updates: Dict[int, int] = {}
    matched_info: Dict[int, Dict] = {}

    for idx, row in after_subs.iterrows():
        s_key = match_subscription_name_to_key(row["service_name"])
        if s_key and s_key in usage_lookup:
            new_cnt = int(usage_lookup[s_key]["sessions_30d"])
            after_subs.at[idx, "monthly_usage_count"] = new_cnt
            usage_updates[int(row["id"])] = new_cnt
            matched_info[int(row["id"])] = usage_lookup[s_key]

    if not usage_updates:
        return summary_df, pd.DataFrame(), {}

    after_ml = analyze_subscriptions_df(after_subs, monthly_income)
    b_map = before_ml.set_index("id").to_dict(orient="index")
    a_map = after_ml.set_index("id").to_dict(orient="index")

    comp_rows = []
    for sub_id, info in matched_info.items():
        b = b_map[sub_id]
        a = a_map[sub_id]
        comp_rows.append(
            {
                "sub_id": sub_id,
                "canonical_key": info["canonical_key"],
                "service_name": b["service_name"],
                "detection_source": info["primary_source"],
                "total_hours_30d": info["total_hours_30d"],
                "latest_title": info["latest_activity"],
                "old_usage": int(b["monthly_usage_count"]),
                "auto_detected_usage": int(a["monthly_usage_count"]),
                "old_cost_per_use": float(b["cost_per_use_inr"]),
                "new_cost_per_use": float(a["cost_per_use_inr"]),
                "old_verdict": b["ml_recommendation"],
                "new_verdict": a["ml_recommendation"],
                "verdict_changed": b["ml_recommendation"] != a["ml_recommendation"],
            }
        )

    if auto_apply and usage_updates:
        bulk_sync_subscription_usage(user_id, usage_updates)

    return summary_df, pd.DataFrame(comp_rows), usage_updates


# ==============================================================================
# LOCALHOST BACKGROUND RECEIVER FOR CHROME / EDGE OTT TRACKER EXTENSION (PORT 8503)
# ==============================================================================
EXTENSION_PORT = 8503
_EXT_LOCK = threading.Lock()
_EXT_ACTIVE_PORT: Optional[int] = None


class ChromeExtensionReceiverHandler(BaseHTTPRequestHandler):
    """Two-way localhost HTTP bridge (127.0.0.1:8503) keeping Extension Popup & Webpage identical."""

    def log_message(self, format, *args):
        return

    def _reply(self, code: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _get_synced_totals(self, username: str) -> list:
        from database import get_connection, get_ignored_free_apps, get_logged_usage_sessions

        uname = (username or "demo_user").strip()
        conn = get_connection()
        row = conn.execute(
            "SELECT id, monthly_income FROM users WHERE LOWER(username) = LOWER(?)", (uname,)
        ).fetchone()
        conn.close()
        if not row:
            return []

        uid, income = int(row["id"]), float(row["monthly_income"] or 35000.0)
        compute_sync_preview_and_apply(uid, income, auto_apply=True)
        logs_df = get_logged_usage_sessions(uid, days=30)
        if logs_df.empty:
            return []

        ignored = set(get_ignored_free_apps(uid))
        if ignored and "canonical_key" in logs_df.columns:
            logs_df = logs_df[~logs_df["canonical_key"].isin(ignored)]
        if logs_df.empty:
            return []

        grp_col = "canonical_key" if "canonical_key" in logs_df.columns else "service_label"
        totals = []
        for key, grp in logs_df.groupby(grp_col):
            meta = SERVICE_CATALOG.get(str(key), {})
            lbl = meta.get("neutral_name") or meta.get("display_name") or str(grp["service_label"].iloc[0])
            totals.append({
                "key": str(key),
                "label": lbl,
                "uses": int(len(grp)),
                "minutes": round(float(grp["duration_minutes"].sum()), 1),
            })
        totals.sort(key=lambda x: (-x["uses"], -x["minutes"]))
        return totals

    def do_OPTIONS(self):
        self._reply(200, {"ok": True})

    def do_GET(self):
        import urllib.parse
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        uname = (qs.get("username", ["demo_user"])[0] or "demo_user").strip()
        self._reply(200, {
            "status": "online",
            "username": uname,
            "totals": self._get_synced_totals(uname),
        })

    def do_POST(self):
        from database import get_connection, record_detected_usage_sessions
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            data = json.loads(raw)
            uname = (data.get("username") or "demo_user").strip()
            incoming = data.get("sessions") or []

            conn = get_connection()
            row = conn.execute(
                "SELECT id FROM users WHERE LOWER(username) = LOWER(?)", (uname,)
            ).fetchone()
            conn.close()
            if not row:
                self._reply(404, {"status": "error", "message": f"User '{uname}' not found"})
                return

            uid = int(row["id"])
            cleaned = []
            for s in incoming:
                dur = float(s.get("duration_minutes", 0))
                if dur < 2.0:
                    continue
                s_key = (
                    s.get("canonical_key")
                    or match_url_to_service(s.get("url", ""))
                    or match_subscription_name_to_key(s.get("service_label", ""))
                )
                if not s_key:
                    continue
                meta = SERVICE_CATALOG.get(s_key, {})
                ts = str(s.get("session_timestamp") or datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                bucket = str(s.get("session_bucket") or f"ext_{s_key}_{ts[:13]}")
                cleaned.append({
                    "canonical_key": s_key,
                    "service_label": meta.get("neutral_name") or meta.get("display_name") or s.get("service_label", s_key),
                    "source_channel": "Chrome Extension",
                    "session_bucket": bucket,
                    "session_timestamp": ts,
                    "duration_minutes": round(dur, 1),
                    "activity_title": str(s.get("activity_title") or s.get("title") or meta.get("display_name", s_key))[:140],
                })

            added = record_detected_usage_sessions(uid, cleaned) if cleaned else 0
            self._reply(200, {
                "status": "ok",
                "username": uname,
                "added_sessions": added,
                "totals": self._get_synced_totals(uname),
            })
        except Exception as exc:
            self._reply(500, {"status": "error", "message": str(exc)})


def ensure_extension_receiver(port: int = EXTENSION_PORT) -> Tuple[bool, int]:
    """Boots the localhost Chrome Extension receiver on a background daemon thread."""
    global _EXT_ACTIVE_PORT
    with _EXT_LOCK:
        if _EXT_ACTIVE_PORT is not None:
            return True, _EXT_ACTIVE_PORT
        init_db()
        for p in [port, port + 1, port + 10]:
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.settimeout(0.25)
                    if s.connect_ex(("127.0.0.1", p)) == 0:
                        _EXT_ACTIVE_PORT = p
                        return True, p
                srv = ThreadingHTTPServer(("127.0.0.1", p), ChromeExtensionReceiverHandler)
                t = threading.Thread(target=srv.serve_forever, daemon=True, name="SubOptimaOTTExtensionReceiver")
                t.start()
                _EXT_ACTIVE_PORT = p
                return True, p
            except OSError:
                continue
        return False, port
