"""The alarm siren: plays on a chosen output device until stopped."""

from __future__ import annotations

import logging
import math
import struct
import threading
import time
import wave
from pathlib import Path

log = logging.getLogger(__name__)
RATE = 48000


def siren_pcm(rate: int = RATE) -> bytes:
    """Stereo 16-bit: four rising/falling beeps then a short gap."""
    out = bytearray()
    for freq in (880, 1175, 1568, 1175):
        n = int(rate * 0.16)
        for k in range(n):
            env = min(1.0, k / 200, (n - k) / 200)  # soften clicks
            v = struct.pack("<h", int(20000 * env * math.sin(2 * math.pi * freq * k / rate)))
            out += v + v
    out += b"\x00" * 4 * int(rate * 0.2)
    return bytes(out)


def output_devices() -> list[str]:
    try:
        import sounddevice as sd
    except Exception:
        return []
    return sorted({d["name"] for d in sd.query_devices() if d["max_output_channels"] > 0})


def find_output_device(sd, wanted: str):
    """Index of the first output device whose name contains `wanted` (MME preferred)."""
    if not wanted:
        return None
    apis = sd.query_hostapis()
    order = {"MME": 0, "Windows DirectSound": 1, "Windows WASAPI": 2}
    cands = [(i, d) for i, d in enumerate(sd.query_devices())
             if d["max_output_channels"] > 0 and wanted.lower() in d["name"].lower()]
    cands.sort(key=lambda c: order.get(apis[c[1]["hostapi"]]["name"], 9))
    return cands[0][0] if cands else None


class Siren:
    def __init__(self, device: str = "", minutes: float = 5, wav_dir: Path | None = None):
        self.device, self.limit = device, minutes * 60
        self.wav_dir = wav_dir
        self.stop_event = threading.Event()

    def start(self) -> "Siren":
        threading.Thread(target=self._run, name="siren", daemon=True).start()
        return self

    def stop(self) -> None:
        self.stop_event.set()

    def _ringing(self, started: float) -> bool:
        return not self.stop_event.is_set() and time.time() - started < self.limit

    def _run(self) -> None:
        started = time.time()
        try:
            import sounddevice as sd
            dev = find_output_device(sd, self.device)
            pcm = siren_pcm()
            with sd.RawOutputStream(samplerate=RATE, channels=2, dtype="int16", device=dev) as stream:
                while self._ringing(started):
                    stream.write(pcm)
            return
        except Exception as e:  # fall back to the default Windows device
            log.warning("chosen speakers failed (%s); using default", e)
        try:
            import winsound
            wav = (self.wav_dir or Path.cwd()) / "siren.wav"
            if not wav.exists():
                _write_wav(wav)
            winsound.PlaySound(str(wav), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
            while self._ringing(started):
                time.sleep(0.3)
            winsound.PlaySound(None, 0)
        except Exception as e:
            log.error("no alarm sound: %s", e)


def _write_wav(path: Path) -> None:
    pcm = siren_pcm(22050)
    mono = b"".join(pcm[i:i + 2] for i in range(0, len(pcm), 4))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(mono)
