"""
CLI: upload a local video as an Instagram Reel.
Credentials are read from .env (same as before).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from instagram import InstagramCredentials, InstagramUploadError, upload_reel

load_dotenv()


def main() -> None:
    parser = argparse.ArgumentParser(description="Upload a local video as an Instagram Reel")
    parser.add_argument("video", nargs="?", default="marik.mp4", help="Path to local video")
    parser.add_argument("-c", "--caption", default="", help="Reel caption")
    args = parser.parse_args()

    ig_user_id = os.getenv("IG_USER_ID", "").strip()
    access_token = os.getenv("ACCESS_TOKEN", "").strip()
    fb_page_id = os.getenv("FB_PAGE_ID", "").strip()
    api_version = os.getenv("API_VERSION", "v25.0").strip()

    missing = [n for n, v in (("IG_USER_ID", ig_user_id), ("ACCESS_TOKEN", access_token)) if not v]
    if missing:
        print(f"Missing in .env: {', '.join(missing)}", file=sys.stderr)
        sys.exit(1)

    video_path = Path(args.video)
    if not video_path.is_file():
        print(f"File not found: {video_path.resolve()}", file=sys.stderr)
        sys.exit(1)

    credentials = InstagramCredentials(
        ig_user_id=ig_user_id,
        access_token=access_token,
        fb_page_id=fb_page_id,
        api_version=api_version,
    )

    try:
        upload_reel(credentials, video_path, args.caption, on_progress=print)
    except InstagramUploadError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)

    print("Done.")


if __name__ == "__main__":
    main()
