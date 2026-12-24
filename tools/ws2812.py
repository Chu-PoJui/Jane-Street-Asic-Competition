# SPDX-License-Identifier: Apache-2.0
"""Build a 60 MHz PinSeq24 WS2812B image. Color values are runtime FIFO data."""
import argparse
from pathlib import Path
from timing24 import compile_text, write_image

# PIN high, SHOUT MSB, PIN low. The last column includes housekeeping.
SEGMENTS = {"legacy": (24, 24, 27), "v6": (19, 19, 38)}
RESET = 18_000


def grb(colors):
    """Input is an iterable of 24-bit RRGGBB integers, first pixel first."""
    payload = bytearray()
    for rgb in colors:
        if type(rgb) is not int or not 0 <= rgb <= 0xffffff:
            raise ValueError("expected an unsigned 24-bit RGB value")
        payload.extend(((rgb >> 8) & 255, rgb >> 16, rgb & 255))
    if not 3 <= len(payload) <= 255:
        raise ValueError("expected 1..85 pixels")
    return bytes(payload)


def source(pixels, profile="legacy"):
    if type(pixels) is not int or not 1 <= pixels <= 85:
        raise ValueError("COUNT needs 1..85 whole pixels")
    if profile not in SEGMENTS:
        raise ValueError("choose legacy or v6")
    head, mid, tail = SEGMENTS[profile]
    period = head + mid + tail
    lines = [
        f"# WS2812B {profile}, {pixels} pixel(s), P0, runtime GRB bytes, MSB first.",
        "# Load with the normal 64-word loader. Preload up to 8 bytes before START.",
        ".clock 60000000",
        f".period last_low {tail} bit0 latch",
        f".check frame {2 + 24*pixels*period} latch",
        f".check latch {RESET} done",
    ]
    for i in range(8):
        ends = f"bit{i+1}" if i < 7 else "bit0 latch"
        lines.append(f".check bit{i} {period} {ends}")
    lines += [
        "        SETIO 1 0 1", f"        DELAY {RESET}",
        f"frame:  COUNT {3*pixels}", "byte:   PULL",
    ]
    for i in range(8):
        lines += [f"bit{i}:   PIN 0 1 {head}", f"        SHOUT 0 MSB {mid}",
                  f"        PIN 0 0 {tail}" if i < 7 else "last_low: PIN 0 0 AUTO"]
    lines += [
        "        LOOP byte", "        DELAY 1  # Match the taken path's PULL.",
        f"latch:  DELAY {RESET}", "done:   HALT HOLD", "",
    ]
    return "\n".join(lines)


def image(pixels, profile="legacy"):
    return compile_text(source(pixels, profile))


def build(prefix, pixels, profile, colors=None):
    text = source(pixels, profile)
    img = compile_text(text)
    prefix = Path(prefix)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    Path(str(prefix) + ".tasm").write_text(text, encoding="utf-8")
    write_image(img, prefix)
    if colors is not None:
        Path(str(prefix) + ".grb").write_bytes(grb(colors))
    return img


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profile", choices=SEGMENTS, default="legacy")
    p.add_argument("--rgb", nargs="+", required=True, help="one RRGGBB value per LED")
    p.add_argument("-o", "--prefix", required=True, help="separate build directory and prefix")
    args = p.parse_args()
    try:
        if any(len(s) != 6 or any(c not in "0123456789ABCDEFabcdef" for c in s) for s in args.rgb):
            raise ValueError("each RGB value must have exactly six hex digits")
        colors = [int(s, 16) for s in args.rgb]
        payload = grb(colors)
        img = build(args.prefix, len(colors), args.profile, colors)
    except ValueError as exc:
        p.error(str(exc))
    print(f"{len(img.words)} instruction words, {len(payload)} GRB bytes")
    print("FIFO order", payload.hex(" "))
    if len(payload) > 8:
        print("Preload 8 bytes. Refill during execution before each subsequent PULL.")


if __name__ == "__main__":
    main()
