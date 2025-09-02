import os
import argparse
import logging
from pathlib import Path

from .scraper import YouTubeAPI, scrape


def parse_args(argv=None):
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


def main(argv=None) -> int:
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
