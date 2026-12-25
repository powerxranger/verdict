"""Download the official Natural Plan data files.

The data is licensed CC-BY 4.0 by DeepMind. See the upstream repository:
https://github.com/google-deepmind/natural-plan
"""

from __future__ import annotations

import argparse
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_URL = "https://raw.githubusercontent.com/google-deepmind/natural-plan/main/data"
FILES = (
    "meeting_planning.json",
    "calendar_scheduling.json",
)


def download_file(
    url: str,
    destination: Path,
    *,
    retries: int = 4,
    timeout: float = 60.0,
) -> None:
    """Download url to destination with retry/backoff on transient errors."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_suffix(destination.suffix + ".part")
    last_error: Exception | None = None

    for attempt in range(1, max(1, retries) + 1):
        try:
            request = urllib.request.Request(
                url, headers={"User-Agent": "verdict-eval/0.1"}
            )
            with urllib.request.urlopen(request, timeout=timeout) as response:
                with temp.open("wb") as handle:
                    while chunk := response.read(1 << 16):
                        handle.write(chunk)
            temp.replace(destination)
            return
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
            temp.unlink(missing_ok=True)
            if attempt >= retries:
                break
            delay = min(2**attempt, 10)
            print(f"Download failed ({exc}); retrying in {delay}s [{attempt}/{retries}]")
            time.sleep(delay)

    raise RuntimeError(
        f"Failed to download {url} after {retries} attempt(s): {last_error}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        default="data/natural_plan",
        help="Directory where the official JSON files should be stored.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download files that already exist.",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=4,
        help="Attempts per file on transient network errors (default: 4).",
    )
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    for filename in FILES:
        destination = data_dir / filename

        if destination.exists() and not args.force:
            print(f"Skipping {destination} (already exists)")
            continue

        url = f"{BASE_URL}/{filename}"
        print(f"Downloading {url} -> {destination}")
        download_file(url, destination, retries=args.retries)


if __name__ == "__main__":
    main()
