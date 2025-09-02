#THUMBSCRAPPER- YouTube Thumbnail Scraper
📸 Collect high-resolution YouTube video thumbnails + metadata for dataset building.
A Python tool to collect YouTube video thumbnails and metadata for any channel, playlist, or search query using the YouTube Data API.

## Features

- Downloads video thumbnails at the highest available resolution.
- Saves video metadata to both CSV and JSONL formats.
- Supports resuming interrupted scraping jobs.
- Flexible: scrape by channel handle, channel ID, playlist ID, or search query.
- Handles API rate limits and errors gracefully.

## Installation

1. **Clone this repository:**
    ```sh
    git clone https://github.com/yourusername/ThumbScrap.git
    cd ThumbScrap
    ```
2. **Install dependencies:**
    ```sh
    pip install -r requirements.txt
    ```

## Getting Started

1. **Obtain a YouTube Data API key:**  
   See [YouTube Data API docs](https://developers.google.com/youtube/v3/getting-started) for instructions.

2. **Set your API key as an environment variable:**
    - On Linux/macOS:
      ```sh
      export YT_API_KEY="your_api_key_here"
      ```
    - On Windows (Command Prompt):
      ```cmd
      set YT_API_KEY=your_api_key_here
      ```
    - Or pass `--api-key` directly to the CLI.

## Usage

Run the scraper from the command line:

```sh
python -m yt_thumb_scraper.cli --query "cats" --out-dir output/cats --max-videos 200
```

**Other options:**
- `--channel-handle @mkbhd`
- `--channel-id UCxxxxxxxxxxxx`
- `--playlist-id PLxxxxxxxxxxxx`
- `--query "search terms"`

**See all options:**
```sh
python -m yt_thumb_scraper.cli --help
```

## Output

- Thumbnails saved in `thumbnails/` subdirectory of your output directory.
- Metadata saved as `metadata.csv` and `metadata.jsonl`.
- Resume state saved as `.state.json` for interrupted jobs.

## Example

Scrape 100 videos from a channel by handle:
```sh
python -m yt_thumb_scraper.cli --channel-handle @mkbhd --out-dir output/mkbhd --max-videos 100
```

## License

MIT License

## Acknowledgements

- [YouTube Data API](https://developers.google.com/youtube/v3)
- [tqdm](https://github.com/tqdm/tqdm)# THUMBSCRAPPER
