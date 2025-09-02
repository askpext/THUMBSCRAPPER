from __future__ import annotations

import os
import sys
import csv
import json
import time
import argparse
import logging
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import requests
from dateutil import parser as dtparser

try:
    from tqdm import tqdm
except Exception:  # pragma: no cover
    def tqdm(x, **kwargs):
        return x

API_BASE = "https://www.googleapis.com/youtube/v3"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "yt-thumb-scraper/1.0"})

# ------------------------- Helpers -------------------------

def backoff_sleep(retry: int) -> None:
    time.sleep(min(60, (2 ** retry)))


def ensure_dir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


def write_jsonl(path: Path, rows: Iterable[Dict]) -> None:
    with path.open("a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def write_csv_header(path: Path, fieldnames: List[str]) -> None:
    write_header = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            w.writeheader()


def write_csv_rows(path: Path, fieldnames: List[str], rows: Iterable[Dict]) -> None:
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        for r in rows:
            w.writerow(r)


def iso_date(s: Optional[str]) -> Optional[str]:
    if not s:
        return None
    return dtparser.parse(s).isoformat()


# ----------------------- API wrappers ----------------------

class YouTubeAPI:
    def __init__(self, api_key: str, max_retries: int = 5):
        self.api_key = api_key
        self.max_retries = max_retries

    def _get(self, endpoint: str, params: Dict) -> Dict:
        params = {**params, "key": self.api_key}
        for attempt in range(self.max_retries):
            try:
                r = SESSION.get(f"{API_BASE}/{endpoint}", params=params, timeout=30)
                if r.status_code == 403 and "quota" in r.text.lower():
                    logging.error("Quota exceeded or forbidden: %s", r.text[:200])
                    raise SystemExit(2)
                r.raise_for_status()
                return r.json()
            except requests.RequestException as e:
                logging.warning("API error (%s): %s", endpoint, e)
                backoff_sleep(attempt)
        raise RuntimeError(f"Failed after {self.max_retries} retries: {endpoint}")

    # Resolve @handle → channelId
    def resolve_handle(self, handle: str) -> Optional[str]:
        handle = handle.lstrip("@")
        data = self._get("search", {
            "part": "snippet",
            "q": f"@{handle}",
            "type": "channel",
            "maxResults": 1,
        })
        items = data.get("items", [])
        if items:
            return items[0]["snippet"]["channelId"]
        return None

    def channel_uploads_playlist(self, channel_id: str) -> Optional[str]:
        data = self._get("channels", {
            "part": "contentDetails",
            "id": channel_id,
            "maxResults": 1,
        })
        items = data.get("items", [])
        if not items:
            return None
        return items[0]["contentDetails"]["relatedPlaylists"].get("uploads")

    def list_playlist_items(self, playlist_id: str, page_token: Optional[str] = None) -> Dict:
        return self._get("playlistItems", {
            "part": "snippet,contentDetails",
            "playlistId": playlist_id,
            "maxResults": 50,
            "pageToken": page_token or "",
        })

    def search_videos(self, query: str, page_token: Optional[str] = None, published_after: Optional[str] = None) -> Dict:
        params = {
            "part": "snippet",
            "q": query,
            "type": "video",
            "maxResults": 50,
            "pageToken": page_token or "",
            "safeSearch": "none",
            "order": "date",
        }
        if published_after:
            params["publishedAfter"] = published_after
        return self._get("search", params)

    def get_videos(self, ids: List[str]) -> Dict:
        return self._get("videos", {
            "part": "snippet,contentDetails,statistics",
            "id": ",".join(ids),
            "maxResults": 50,
        })


# ---------------------- Core scraping ----------------------

THUMB_KEYS = [
    ("maxres", "maxres"),
    ("standard", "sd"),
    ("high", "hq"),
    ("medium", "mq"),
    ("default", "default"),
]


def choose_best_thumb(snippet: Dict) -> Optional[Tuple[str, int, int]]:
    thumbs = snippet.get("thumbnails", {})
    for key, _alias in THUMB_KEYS:
        info = thumbs.get(key)
        if info and info.get("url"):
            return info["url"], info.get("width", 0), info.get("height", 0)
    return None


def download_thumb(url: str, out_path: Path) -> bool:
    try:
        r = SESSION.get(url, timeout=60)
        r.raise_for_status()
        out_path.write_bytes(r.content)
        return True
    except requests.RequestException as e:
        logging.warning("Failed to download %s: %s", url, e)
        return False


def scrape(
    api: YouTubeAPI,
    out_dir: Path,
    channel_handle: Optional[str] = None,
    channel_id: Optional[str] = None,
    playlist_id: Optional[str] = None,
    query: Optional[str] = None,
    max_videos: int = 1000,
    since: Optional[str] = None,
    state_file: Optional[Path] = None,
) -> None:
    ensure_dir(out_dir)
    thumbs_dir = out_dir / "thumbnails"
    ensure_dir(thumbs_dir)

    csv_path = out_dir / "metadata.csv"
    jsonl_path = out_dir / "metadata.jsonl"
    state_path = state_file or (out_dir / ".state.json")

    fieldnames = [
        "videoId", "publishedAt", "title", "channelId", "channelTitle", "categoryId",
        "viewCount", "likeCount", "commentCount", "durationISO", "definition",
        "thumbUrl", "thumbW", "thumbH", "thumbPath"
    ]
    write_csv_header(csv_path, fieldnames)

    # Load resume state
    state = {"nextPageToken": None, "done": False, "count": 0}
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text())
        except Exception:
            pass

    # Determine source iterator
    published_after = iso_date(since)

    if channel_handle and not channel_id:
        cid = api.resolve_handle(channel_handle)
        if not cid:
            raise SystemExit(f"Unable to resolve handle @{channel_handle}")
        channel_id = cid

    if channel_id and not playlist_id and not query:
        playlist_id = api.channel_uploads_playlist(channel_id)
        if not playlist_id:
            raise SystemExit("Channel uploads playlist not found")

    def iter_video_ids():
        count = 0
        token = state.get("nextPageToken")
        while True:
            if playlist_id:
                data = api.list_playlist_items(playlist_id, token)
                items = data.get("items", [])
                for it in items:
                    vid = it.get("contentDetails", {}).get("videoId")
                    if vid:
                        yield vid
                        count += 1
                        if count >= max_videos:
                            return
                token = data.get("nextPageToken")
                state.update({"nextPageToken": token})
                state_path.write_text(json.dumps(state))
                if not token:
                    return
            elif query:
                data = api.search_videos(query, token, published_after)
                items = data.get("items", [])
                for it in items:
                    vid = it.get("id", {}).get("videoId")
                    if vid:
                        yield vid
                        count += 1
                        if count >= max_videos:
                            return
                token = data.get("nextPageToken")
                state.update({"nextPageToken": token})
                state_path.write_text(json.dumps(state))
                if not token:
                    return
            else:
                raise SystemExit("Provide one of: --channel-id/--channel-handle, --playlist-id, or --query")

    batch_size = 50
    rows_csv: List[Dict] = []
    rows_jsonl: List[Dict] = []

    seen = set()

    try:
        ids_iter = iter_video_ids()
        batch: List[str] = []
        for vid in tqdm(ids_iter, desc="Collecting video IDs"):
            if vid in seen:
                continue
            seen.add(vid)
            batch.append(vid)
            if len(batch) >= batch_size:
                _process_batch(api, batch, thumbs_dir, rows_csv, rows_jsonl)
                batch = []
        if batch:
            _process_batch(api, batch, thumbs_dir, rows_csv, rows_jsonl)
    finally:
        # Flush to disk
        write_csv_rows(csv_path, fieldnames, rows_csv)
        write_jsonl(jsonl_path, rows_jsonl)
        state.update({"done": True})
        state_path.write_text(json.dumps(state))


def _process_batch(api: YouTubeAPI, batch: List[str], thumbs_dir: Path,
                   rows_csv: List[Dict], rows_jsonl: List[Dict]) -> None:
    data = api.get_videos(batch)
    items = data.get("items", [])
    for it in items:
        vid = it.get("id")
        snippet = it.get("snippet", {})
        stats = it.get("statistics", {})
        content = it.get("contentDetails", {})
        best = choose_best_thumb(snippet)
        thumb_url, w, h = (best if best else (None, None, None))

        out_path = None
        if thumb_url:
            out_path = thumbs_dir / f"{vid}.jpg"
            if not out_path.exists():
                download_thumb(thumb_url, out_path)

        row = {
            "videoId": vid,
            "publishedAt": snippet.get("publishedAt"),
            "title": snippet.get("title"),
            "channelId": snippet.get("channelId"),
            "channelTitle": snippet.get("channelTitle"),
            "categoryId": snippet.get("categoryId"),
            "viewCount": stats.get("viewCount"),
            "likeCount": stats.get("likeCount"),
            "commentCount": stats.get("commentCount"),
            "durationISO": content.get("duration"),
            "definition": content.get("definition"),
            "thumbUrl": thumb_url,
            "thumbW": w,
            "thumbH": h,
            "thumbPath": str(out_path) if out_path else None,
        }
        rows_csv.append(row)
        rows_jsonl.append(row)


# --------------------------- CLI ---------------------------

def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="YouTube thumbnail dataset builder")
    g_target = p.add_mutually_exclusive_group(required=True)
    g_target.add_argument("--channel-handle", type=str, help="Channel @handle, e.g. @mkbhd")
    g_target.add_argument("--channel-id", type=str, help="Channel ID, e.g. UC...")
    g_target.add_argument("--playlist-id", type=str, help="Playlist ID")
    g_target.add_argument("--query", type=str, help="Search query for videos")

    p.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    p.add_argument("--max-videos", type=int, default=1000, help="Max number of videos to fetch")
    p.add_argument("--since", type=str, default=None, help="ISO date filter, e.g. 2023-01-01")

    p.add_argument("--api-key", type=str, default=os.getenv("YT_API_KEY"), help="YouTube Data API key")
    p.add_argument("--log-level", type=str, default="INFO", choices=["DEBUG","INFO","WARNING","ERROR"]) 

    return p.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level), format="%(levelname)s: %(message)s")

    if not args.api_key:
        logging.error("Provide --api-key or set YT_API_KEY env var")
        return 2

    api = YouTubeAPI(args.api_key)

    try:
        scrape(
            api,
            out_dir=args.out_dir,
            channel_handle=args.channel_handle,
            channel_id=args.channel_id,
            playlist_id=args.playlist_id,
            query=args.query,
            max_videos=args.max_videos,
            since=args.since,
        )
        logging.info("Done. Output saved to %s", args.out_dir)
        return 0
    except KeyboardInterrupt:
        logging.warning("Interrupted by user. Partial results saved.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
