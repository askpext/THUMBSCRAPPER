#!/bin/bash
# Example: collect 200 cat thumbnails into dataset/
export YT_API_KEY="your_api_key_here"

python -m yt_thumb_scraper.cli \
    --query "cats" \
    --out-dir dataset/cats \
    --max-videos 200
