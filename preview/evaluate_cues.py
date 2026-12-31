"""Offline engineering checks. No training, subject identifiers or images in evidence."""

import json
import platform
from pathlib import Path
from time import perf_counter

import av
import cv2
import numpy as np
import psutil
from eon_ers.signals import Detector

from preview.engine import Engine

ROOT = Path("build")


def make_inputs():
    import hashlib

    image = (ROOT / "ers-nasa.png").read_bytes()
    assert (
        hashlib.sha256(image).hexdigest()
        == "88431cd9653ccd539741b555fb0a46b61558b301d4110412b5bc28b5e3ea6cb5"
    )
    img = cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_COLOR)

    frame = cv2.cvtColor(img, cv2.COLOR_BGR2YUV_I420).tobytes()
    (ROOT / "ers-camera.y4m").write_bytes(
        b"YUV4MPEG2 W512 H512 F10:1 Ip A1:1 C420jpeg\n" + (b"FRAME\n" + frame) * 10
    )

    def resize(x, w):
        return cv2.resize(x, (w, round(w * x.shape[0] / x.shape[1])))

    def rotate(x, a):
        return cv2.warpAffine(x, cv2.getRotationMatrix2D((256, 256), a, 1), (512, 512))

    # Fixed transformations of the reference scene, independent of detector outputs.
    cases = {
        "frontal": img,
        "rotate": rotate(img, 13),
        "dim": (img * 0.38).astype(np.uint8),
        "bright": cv2.convertScaleAbs(img, alpha=1.18, beta=16),
        "small": resize(img, 160),
        "large": resize(img, 1024),
        "close": resize(img[:225, 115:340], 452),
        "portrait": cv2.resize(img[:450, 80:380], (452, 678)),
        "pair": np.hstack([img, cv2.flip(img, 1)]),
        "blur": cv2.GaussianBlur(img, (17, 17), 4),
        "obscured": img.copy(),
        "gray": cv2.cvtColor(img, cv2.COLOR_BGR2GRAY),
        "alpha": cv2.cvtColor(img, cv2.COLOR_BGR2BGRA),
        "empty": np.full_like(img, 120),
    }
    cases["obscured"][136:182, :] = 40
    cases["alpha"][:, :30, 3] = 0
    for name, x in cases.items():
        suffix = ".jpg" if name == "portrait" else ".png"
        cv2.imwrite(str(ROOT / ("case-" + name + suffix)), x)
    with av.open(str(ROOT / "case-frames.webm"), "w") as mux:
        track = mux.add_stream("libvpx", rate=10)
        track.codec_context.width = track.codec_context.height = 512
        track.codec_context.pix_fmt = "yuv420p"
        for i in range(10):
            frame = av.VideoFrame.from_ndarray(rotate(img, i - 4), format="bgr24")
            frame.pts = i
            mux.mux(track.encode(frame))
        mux.mux(track.encode())
    return cases


def stats(values):
    return dict(
        n=len(values),
        median_ms=float(np.median(values)),
        p95_ms=float(np.percentile(values, 95)),
    )


def main():
    cases = make_inputs()
    proc = psutil.Process()
    start = perf_counter()
    e = Engine(models_dir=ROOT / "ers-models")
    report = dict(
        platform=platform.platform(),
        cpu=platform.processor(),
        logical_cpus=psutil.cpu_count(),
        memory_bytes=psutil.virtual_memory().total,
        thread_limit=1,
        python=platform.python_version(),
        opencv=cv2.__version__,
        init_ms=(perf_counter() - start) * 1000,
        load_ms=e.load_ms,
        config=e.fingerprint,
        tests=[],
        profiles={},
    )
    legacy = Detector()
    try:
        for name, x in cases.items():
            data = next(ROOT.glob("case-" + name + ".*")).read_bytes()
            d = e.run(name, {"vision": data})
            m = d["media"]["vision"]
            det = m["face_detection"]
            boxes = det["boxes"]
            h, w = x.shape[:2]
            expected = {"empty": 0, "pair": 2}.get(name, 1)
            ok = all(
                0 <= b["x"] < b["x"] + b["width"] <= w
                and 0 <= b["y"] < b["y"] + b["height"] <= h
                for b in boxes
            )
            old = legacy.detect(
                cv2.imdecode(np.frombuffer(data, np.uint8), 1)[:, :, ::-1]
            )
            report["tests"].append(
                dict(
                    case=name,
                    size=[w, h],
                    expected=expected,
                    actual=len(boxes),
                    legacy_count=len(old["boxes"]),
                    valid_bounds=ok,
                    matched=len(boxes) == expected and ok,
                    detector=det["detector"],
                    status=det["status"],
                    reason=det["reason"],
                    timing=d["timing"]["vision"],
                    category=d["estimate"]["estimated_signals"]["category"],
                )
            )
        parts = dict(
            vision=(ROOT / "case-portrait.jpg").read_bytes(),
            audio=(ROOT / "ers-speech.wav").read_bytes(),
            video=(ROOT / "case-frames.webm").read_bytes(),
        )
        report["sizes"] = {k: len(v) for k, v in parts.items()}
        for keys in [
            "vision",
            "audio",
            "video",
            "vision video",
            "audio video",
            "vision audio",
            "vision audio video",
        ]:
            sample = {k: parts[k] for k in keys.split()}
            runs = []
            start = perf_counter()
            rss = []
            for i in range(21 if len(sample) == 1 else 6):
                d = e.run(str(i), sample)
                rss.append(proc.memory_info().rss)
                runs.append(d)
            duration = perf_counter() - start
            eout = d["estimate"]
            report["profiles"][keys] = dict(
                status=eout["status"],
                used=eout["fusion"]["used"],
                conflict=eout["conflict"],
                first_ms=runs[0]["backend_ms"],
                warm=stats([r["backend_ms"] for r in runs[1:]]),
                requests_per_second=len(runs) / duration,
                max_sampled_rss=max(rss),
                components={
                    k: {
                        p: stats([r["timing"][k][p] for r in runs[1:]])
                        for p, v in d["timing"][k].items()
                        if v is not None
                    }
                    for k in sample
                },
            )
        print(json.dumps(report, indent=2))
    finally:
        e.close()


if __name__ == "__main__":
    main()
