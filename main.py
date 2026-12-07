#!/usr/bin/env python3
"""Astral Age Sprint entry point (runs in the make.fun sandbox).

Copies the pre-rendered 8-still sheet (keyframes.jpg, made from video.mp4
with the kit's exact ffmpeg commands) to /output/entry.png and prints the
path. Standard library only; no network, no ffmpeg, no video work here --
the video itself was rendered on the author's own machine by
generate_video.py and is committed in this repository as video.mp4.
"""
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
SHEET = os.path.join(HERE, "keyframes.jpg")


def main():
    if not os.path.isfile(SHEET):
        raise SystemExit("keyframes.jpg missing next to main.py")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "entry.png")
    shutil.copyfile(SHEET, out)
    print(out)


if __name__ == "__main__":
    main()
