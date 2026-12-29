"""Source 2 compiled `.vsnd_c` sound header reader ported from Source 2 Viewer (ValveResourceFormat)."""

from __future__ import annotations

import struct
from typing import Any

from vrf_icons import read_blocks

_AUDIO_FORMATS = {0: "PCM16", 1: "PCM8", 2: "MP3", 3: "ADPCM"}


def read_vsnd_header(raw: bytes) -> dict[str, Any] | None:
    """Parse `.vsnd_c` v4 `DATA` header (`sample_rate`, `channels`, `bits`, `sample_count`, `duration`, `loop_start`, `loop_end`, `loops`)."""
    try:
        res_ver, blocks = read_blocks(raw)
    except (ValueError, struct.error):
        return None
    if res_ver >= 5 or "DATA" not in blocks:
        return None
    data = blocks["DATA"][1]
    if len(data) < 28:
        return None
    sample_rate, bits_fmt, channels, sample_size, sample_count, loop_start, loop_end = struct.unpack_from("<IIIIIii", data, 0)
    if sample_rate <= 0:
        return None
    return {
        "res_ver": res_ver,
        "sample_rate": int(sample_rate),
        "bits": int(bits_fmt),
        "channels": int(channels or 1),
        "sample_size": int(sample_size),
        "sample_count": int(sample_count),
        "duration": float(sample_count / sample_rate) if sample_count else 0.0,
        "loop_start": int(loop_start),
        "loop_end": int(loop_end),
        "loops": loop_start >= 0,
        "format": _AUDIO_FORMATS.get(bits_fmt, "UNKNOWN"),
    }
