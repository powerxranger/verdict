"""Download the official Natural Plan data files.

The data is licensed CC-BY 4.0 by DeepMind. See the upstream repository:
https://github.com/google-deepmind/natural-plan
"""

from __future__ import annotations

import argparse
import urllib.request
from pathlib import Path

BASE_URL = "https://raw.githubusercontent.com/google-deepmind/natural-plan/main/data"
FILES = (
    "meeting_planning.json",
    "calendar_scheduling.json",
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
        urllib.request.urlretrieve(url, destination)


if __name__ == "__main__":
    main()
