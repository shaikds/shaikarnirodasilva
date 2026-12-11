"""Damage simulator: clean dry stem → (degraded phone-like recording, aligned target).

Stages run in physical recording order, each switchable and seeded:

1. source  clean excerpt with activity, random level
2. room    convolve with an RIR; target = dry shifted by the direct-path delay
3. noise   additive noise at a random SNR (music-free noise sets)
4. mic     device IR, random shelves and band limits (zero-phase: no time shift)
5. phone   AGC / compressor, clipping, noise-suppression artifacts, resampling,
           AAC/Opus round trip (codec delay removed)

``DamageSimulator(cfg, pools, seed).sample(i)`` is deterministic in (seed, i).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy import signal

from studio_sound.sim import dsp


@dataclass
class State:
    sr: int
    n: int                      # output length in samples
    x: np.ndarray               # current degraded signal (length n)
    target: np.ndarray          # aligned clean target (length n)
    params: dict = field(default_factory=dict)
    gain: float = 1.0           # global linear gain applied to x so far (tracked-level mode)
    pre_clip_peak: float = 0.0  # peak entering the clipping stage (test hook)


def _u(rng, lo_hi):
    lo, hi = lo_hi
    return float(rng.uniform(lo, hi))


def _choice(rng, seq):
    return seq[int(rng.integers(len(seq)))]


class DamageSimulator:
    def __init__(self, cfg: dict, pools: dict, seed: int = 0):
        self.cfg, self.sim, self.pools, self.seed = cfg, cfg["sim"], pools, seed
        self.sr = cfg["audio"]["sample_rate"]
        self.seconds = float(cfg["audio"]["segment_seconds"])

    def _on(self, rng, name: str) -> bool:
        c = self.sim.get(name, {})
        return bool(c.get("enabled", False)) and rng.random() < c.get("prob", 1.0)

    # ------------------------------------------------------------ public

    def sample(self, index: int) -> dict:
        rng = np.random.default_rng([self.seed, index])
        sr = self.sr
        n = int(round(self.seconds * sr))
        pre = int(self.sim.get("preroll_seconds", 1.0) * sr)
        dry_ext, p = self.source(rng, n + pre)
        st = State(sr, n, dry_ext[pre:].copy(), dry_ext[pre:].copy(), {"index": index, **p})
        if self._on(rng, "room"):
            self.room(rng, st, dry_ext, pre)
        if self._on(rng, "noise"):
            self.noise(rng, st)
        if self._on(rng, "mic"):
            self.mic(rng, st)
        self._headroom(st)
        if self._on(rng, "phone"):
            self.phone(rng, st)
        else:
            st.pre_clip_peak = float(np.max(np.abs(st.x)))
        self.output(rng, st)
        assert len(st.x) == n and len(st.target) == n
        return {"degraded": st.x.astype(np.float32), "target": st.target.astype(np.float32),
                "params": st.params, "pre_clip_peak": st.pre_clip_peak}

    # ------------------------------------------------------------ 1. source

    def source(self, rng, length: int) -> tuple[np.ndarray, dict]:
        c = self.sim["source"]
        sr = self.sr
        best, best_act, meta = None, -1.0, {}
        for _ in range(int(c.get("max_tries", 20))):
            x, m = self.pools["source"].item(rng, length / sr)
            if len(x) < length:  # short file: pad at the start (pre-roll), keep the audio in the excerpt
                x = np.concatenate([np.zeros(length - len(x), np.float32), x])
            x = x[-length:]
            act = float(dsp.active_frames(x[-int(self.seconds * sr):], sr, floor_db=-60).mean())
            if dsp.rms(x) > 1e-5 and act > best_act:
                best, best_act, meta = x, act, m
            if act >= c.get("min_activity", 0.5):
                break
        if best is None:
            raise RuntimeError("source pool returned only silence")
        level = _u(rng, c.get("level_dbfs", [-30, -18]))
        x = best * (dsp.db_to_lin(level) / dsp.active_rms(best, sr))
        peak = float(np.max(np.abs(x)))
        if peak > 0.99:
            x *= 0.99 / peak
        return x.astype(np.float32), {"source_file": meta.get("file"), "source_dataset": meta.get("dataset"),
                                      "source_label": meta.get("label"), "source_start": meta.get("start"),
                                      "source_level_dbfs": round(level, 2), "source_activity": round(best_act, 3)}

    # ------------------------------------------------------------ 2. room

    def room(self, rng, st: State, dry_ext: np.ndarray, pre: int) -> None:
        h, m = self.pools["rir"].item(rng)
        h = h.astype(np.float64)
        d = dsp.direct_path_index(h, sr=st.sr)
        keep = int(0.1 * st.sr)            # trim long pre-delays, keep ≤ 100 ms before the direct path
        if d > keep:
            h, d = h[d - keep:], keep
        h = h / (abs(h[d]) + 1e-12)        # direct path at unit gain → target level = direct sound
        h = h[: int(self.sim["room"].get("max_rir_seconds", 2.0) * st.sr)]
        wet = dsp.convolve(dry_ext, h.astype(np.float32))
        st.x = wet[pre: pre + st.n]
        st.target = dry_ext[pre - d: pre - d + st.n].copy()
        tail = h[d + 1:]
        drr = 10 * math.log10(1.0 / (np.sum(tail**2) + 1e-12))
        st.params.update(room_ir=m.get("file"), room_ir_dataset=m.get("dataset"), room_ir_label=m.get("label"),
                         room_direct_delay=d, room_drr_db=round(drr, 2))

    # ------------------------------------------------------------ 3. noise

    def noise(self, rng, st: State) -> None:
        c = self.sim["noise"]
        sig = dsp.active_rms(st.x, st.sr)
        total = np.zeros(st.n, np.float32)
        names = []
        for k in range(2 if rng.random() < c.get("second_noise_prob", 0.0) else 1):
            z, m = self.pools["noise"].item(rng, self.seconds)
            z = z / (dsp.rms(z) + 1e-12)
            if len(z) < 0.5 * st.n:  # a short event (tap, door, laugh): a few occurrences with gaps, not a loop
                ev = np.zeros(st.n, np.float32)
                for _ in range(int(rng.integers(1, 4))):
                    s = int(rng.integers(0, st.n - len(z) + 1))
                    ev[s: s + len(z)] = z
                z = ev
            elif len(z) < st.n:
                z = np.tile(z, int(np.ceil(st.n / len(z))))
            z = z[: st.n]
            total += z * (1.0 if k == 0 else _u(rng, [0.1, 0.7]))
            names.append(m.get("file"))
        snr = _u(rng, c["snr_db"])
        st.x = st.x + total * (sig / dsp.db_to_lin(snr) / (dsp.active_rms(total, st.sr) + 1e-12))
        st.params.update(noise_files="|".join(map(str, names)), noise_snr_db=round(snr, 2))

    # ------------------------------------------------------------ 4. mic

    def mic(self, rng, st: State) -> None:
        c, sr, x = self.sim["mic"], st.sr, st.x
        p = {}
        if "mic_ir" in self.pools and rng.random() < c.get("ir_prob", 0.7):
            h, m = self.pools["mic_ir"].item(rng)
            h = h[int(np.argmax(np.abs(h))):]  # peak at t=0: no time shift
            before = dsp.rms(x)
            x = dsp.convolve(x, h)
            x *= before / (dsp.rms(x) + 1e-12)
            p["mic_ir"] = m.get("file")
        for kind in ("low", "high"):
            g, f = _u(rng, c[f"{kind}_shelf_db"]), _u(rng, c[f"{kind}_shelf_hz"])
            x = dsp.shelf(x, kind, f, g, sr)
            p[f"mic_{kind}_shelf"] = f"{g:.1f}dB@{f:.0f}Hz"
        hp = _u(rng, c["highpass_hz"]) if rng.random() < c.get("highpass_prob", 0.5) else None
        lp = _u(rng, c["lowpass_hz"]) if rng.random() < c.get("lowpass_prob", 0.5) else None
        x = dsp.band_limit(x, sr, hp, lp)
        p.update(mic_highpass_hz=round(hp or 0), mic_lowpass_hz=round(lp or 0))
        st.x = x
        st.params.update(p)

    # ------------------------------------------------------------ 5. phone

    def phone(self, rng, st: State) -> None:
        c, sr = self.sim["phone"], st.sr
        if rng.random() < c["agc"]["prob"]:
            self._agc(rng, st, c["agc"])
        if rng.random() < c["compressor"]["prob"]:
            self._compressor(rng, st, c["compressor"])
        st.pre_clip_peak = float(np.max(np.abs(st.x)))
        if rng.random() < c["clipping"]["prob"]:
            self._clip(rng, st, c["clipping"])
        else:
            self._headroom(st)
        if rng.random() < c["noise_suppression"]["prob"]:
            self._noise_suppression(rng, st, c["noise_suppression"])
        if rng.random() < c["resample"]["prob"]:
            low = int(_choice(rng, [r for r in c["resample"]["rates"] if r < sr] or [sr]))
            st.x = dsp.resample(dsp.resample(st.x, sr, low), low, sr)[: st.n]
            st.params["phone_resample_hz"] = low
        if rng.random() < c["codec"]["prob"]:
            cc = c["codec"]
            codec = "opus" if rng.random() < cc.get("opus_prob", 0.4) else "aac"
            kbps = int(_choice(rng, cc[f"{codec}_kbps"]))
            st.x = dsp.codec_roundtrip(st.x, sr, codec, kbps)
            st.params["phone_codec"] = f"{codec}@{kbps}k"

    def _agc(self, rng, st, c):
        sr, x = st.sr, st.x
        target, boost = _u(rng, c["target_dbfs"]), _u(rng, c["max_boost_db"])
        att, rel = _u(rng, c["attack_s"]), _u(rng, c["release_s"])
        env = dsp.envelope_db(x, sr, 0.05)

        def gain(idx, hop):
            g = np.clip(target - env[idx], -30.0, boost)
            return dsp.smooth_gain(g, sr / hop, att, rel)

        g = dsp.decimated_gain(x, sr, gain)
        st.x = (x * 10 ** (g / 20)).astype(np.float32)
        st.params.update(phone_agc=f"{target:.0f}dBFS,+{boost:.0f}dB,a{att * 1e3:.0f}ms,r{rel * 1e3:.0f}ms")

    def _compressor(self, rng, st, c):
        sr, x = st.sr, st.x
        thr, ratio = _u(rng, c["threshold_db"]), _u(rng, c["ratio"])
        att, rel = _u(rng, c["attack_s"]), _u(rng, c["release_s"])
        level = dsp.active_rms(x, sr)
        thr_abs = 20 * math.log10(level) + thr + 15  # threshold relative to the signal's level
        env = dsp.envelope_db(x, sr, 0.005)

        def gain(idx, hop):
            g = np.minimum(0.0, (thr_abs - env[idx]) * (1 - 1 / ratio))
            return dsp.smooth_gain(g, sr / hop, att, rel)

        y = x * 10 ** (dsp.decimated_gain(x, sr, gain) / 20)
        st.x = (y * level / (dsp.active_rms(y, sr) + 1e-12)).astype(np.float32)
        st.params.update(phone_compressor=f"thr{thr:.0f},r{ratio:.1f}")

    def _clip(self, rng, st, c):
        drive = _u(rng, c["drive_db"])
        y = st.x / max(st.pre_clip_peak, 1e-9) * dsp.db_to_lin(drive)  # peak → 0 dBFS, then overdrive
        soft = rng.random() < c.get("soft_prob", 0.5)
        y = np.tanh(y) if soft else np.clip(y, -1.0, 1.0)
        st.gain *= dsp.db_to_lin(drive) / max(st.pre_clip_peak, 1e-9)
        st.params.update(phone_clip=f"{'soft' if soft else 'hard'},+{drive:.1f}dB",
                         phone_clip_fraction=round(float(np.mean(np.abs(y) > 0.99)), 4))
        st.x = y.astype(np.float32)

    def _noise_suppression(self, rng, st, c):
        sr = st.sr
        nfft = 1024 if sr > 24000 else 512
        alpha, floor = _u(rng, c["over_subtraction"]), _u(rng, c["floor"])
        _, _, z = signal.stft(st.x, sr, nperseg=nfft, noverlap=nfft * 3 // 4)
        mag = np.abs(z)
        noise = np.percentile(mag, 10, axis=1, keepdims=True)
        g = np.maximum(1 - alpha * noise / (mag + 1e-9), floor)
        _, y = signal.istft(z * g, sr, nperseg=nfft, noverlap=nfft * 3 // 4)
        st.x = dsp.shift_to(y.astype(np.float32), 0, st.n)
        st.params.update(phone_ns=f"a{alpha:.1f},f{floor:.2f}")

    # ------------------------------------------------------------ helpers

    def _headroom(self, st: State) -> None:
        """Linear scaling so nothing clips before the clipping stage."""
        peak = float(np.max(np.abs(st.x)))
        if peak > 0.99:
            st.x = st.x * (0.99 / peak)
            st.gain *= 0.99 / peak

    def output(self, rng, st: State) -> None:
        c = self.sim.get("output", {})
        if c.get("target_level", "canonical") == "canonical":
            t = st.target * (dsp.db_to_lin(c.get("target_dbfs", -20.0)) / dsp.active_rms(st.target, st.sr))
            peak = float(np.max(np.abs(t)))
            st.target = t * (0.99 / peak) if peak > 0.99 else t
            lvl = _u(rng, c.get("degraded_peak_dbfs", [-6, -1]))
            st.x = st.x * (dsp.db_to_lin(lvl) / (float(np.max(np.abs(st.x))) + 1e-12))
            st.params["out_degraded_peak_dbfs"] = round(lvl, 2)
        else:  # tracked: same global gains on both (exact when no AGC/compressor ran)
            st.target = st.target * st.gain
            joint = max(float(np.max(np.abs(st.x))), float(np.max(np.abs(st.target))))
            if joint > 0.99:
                st.x, st.target = st.x * (0.99 / joint), st.target * (0.99 / joint)
