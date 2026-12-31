"""Run with Playwright Chromium against a running local preview, synthetic devices only."""

import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

PORT = int(os.environ.get("ERS_TEST_PORT", "8765"))
URL = f"http://127.0.0.1:{PORT}"
folder = Path(sys.argv[1])
cues = "--cues" in sys.argv
camera_args = []
if cues:
    sys.argv.remove("--cues")
    camera_args.append(
        "--use-file-for-fake-video-capture="
        + str((folder / "ers-camera.y4m").resolve())
    )
with sync_playwright() as pw:
    browser = pw.chromium.launch(
        args=[
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            *camera_args,
        ]
    )
    p = browser.new_page(viewport=dict(width=1366, height=860))
    print(browser.version)
    errors = []
    p.on("pageerror", lambda e: errors.append(e.stack))
    p.on(
        "request",
        lambda r: (
            errors.append(r.url)
            if r.url.startswith("http") and not r.url.startswith(URL + "/")
            else None
        ),
    )
    p.set_default_timeout(6000)
    p.goto(URL)

    def el(key):
        return p.locator("#" + key)

    def click(key):
        el(key).click()

    def infer():
        with p.expect_response(
            lambda r: r.url == URL + "/api/infer" and r.request.method == "POST"
        ) as req:
            click("run")
        d = req.value.json()
        assert req.value.ok, d
        expect(el("details")).to_be_enabled()
        print(
            d["requested"],
            d["estimate"]["estimated_signals"]["category"],
            d["backend_ms"],
            p.inner_text("#metricGrid").replace("\n", " "),
        )
        if cues:
            assert d["mode"] == "EXPERIMENTAL_CUES"
            expect(el("answer")).to_contain_text(d["id"])
            expect(el("resultState")).to_have_text(
                d["estimate"]["status"].replace("_", " ").capitalize()
            )
            return d
        assert d["mode"] == "SIGNAL_ANALYSIS" and not d["model_artifact_sha256"]
        assert (
            not d["estimate"]["fusion"]["used"]
            and d["estimate"]["estimated_signals"]["category"] is None
        )
        expect(el("answer")).to_contain_text(d["id"])
        expect(el("resultState")).to_have_text("Model unavailable")
        return d

    expect(el("models")).to_contain_text(
        "3 / 3 experimental" if cues else "Models unavailable"
    )
    assert p.evaluate("document.querySelector('video').srcObject===null")
    click("startCam")
    # Device acquisition can outlast the UI assertion budget on Windows.
    p.wait_for_function(
        """() => document.querySelector('video').srcObject?.getVideoTracks()[0]?.readyState === 'live'""",
        timeout=12000,
    )
    expect(el("camState")).to_have_text("Live")
    assert p.evaluate(
        "window.track=document.querySelector('video').srcObject.getVideoTracks()[0]; document.querySelector('video').videoWidth>0"
    )
    click("pauseCam")
    click("pauseCam")
    click("snap")
    d = infer()
    if cues:
        assert d["media"]["vision"]["face_detection"]["boxes"]
        assert d["estimate"]["estimated_signals"]["category"]
        expect(el("faceLayer")).to_be_visible()
        click("overlays")
        expect(el("faceLayer")).to_be_hidden()
        click("overlays")
    click("continuous")
    el("interval").select_option("250")
    click("run")
    expect(el("record2")).to_be_visible()
    click("stopCam")
    assert p.evaluate(
        "track.readyState==='ended' && document.querySelector('canvas').width===0"
    )
    if cues:
        click("startCam")
        expect(el("camState")).to_have_text("Live")
        p.evaluate(
            "document.querySelector('video').srcObject.getVideoTracks()[0].dispatchEvent(new Event('ended'))"
        )
        expect(el("error")).to_contain_text("Camera disconnected")
        click("nav-vision")
        el("file-vision").set_input_files(folder / "case-portrait.jpg")
        portrait = infer()["estimate"]
        assert portrait["status"] == "SUCCESS"
        row = portrait["modalities"]["vision"]["evidence"][0]
        rendered = p.locator("#answer .score b").all_text_contents()
        assert len(rendered) == len(row["scores"])
        for got, raw in zip(rendered, row["scores"].values(), strict=True):
            if 0 < raw < 1:
                assert 0 < float(got) < 1
        expect(el("faceLayer")).to_be_visible()
        p.screenshot(path=folder / "cue-portrait.png", full_page=True)
        click("clear-vision")
        el("file-vision").set_input_files(folder / "case-pair.png")
        d = infer()
        assert len(d["media"]["vision"]["face_detection"]["boxes"]) == 2
        assert not d["estimate"]["estimated_signals"]["category"]
        click("nav-audio")
        el("file-audio").set_input_files(folder / "ers-speech.wav")
        assert infer()["estimate"]["status"] == "SUCCESS"
        click("nav-multi")
        el("file-vision").set_input_files(folder / "case-portrait.jpg")
        click("enable-audio")
        click("enable-video")
        el("file-video").set_input_files(folder / "case-frames.webm")
        d = infer()
        assert set(d["estimate"]["fusion"]["used"]) == {"vision", "video"}
        click("nav-live")
    click("sample")
    d = infer()
    assert d["media"]["vision"]["original_media"]["width"] == 48
    expect(el("answer")).to_contain_text("48 × 48")
    p.screenshot(path=folder / "analysis.png", full_page=True)
    click("details")
    expect(el("content")).to_contain_text(d["id"])
    click("close")
    click("clear-vision")
    el("file-vision").set_input_files(folder / "frame.png")
    infer()
    expect(el("answer")).to_contain_text("Low resolution")
    click("clear-vision")
    el("file-vision").set_input_files(folder / "unknown.png")
    infer()
    expect(el("answer")).to_contain_text("No face detected")
    click("clear-vision")
    el("file-vision").set_input_files(
        dict(name="bad.png", mimeType="image/png", buffer=b"bad")
    )
    expect(el("error")).to_be_visible()
    expect(el("details")).to_be_disabled()
    click("nav-audio")
    click("record")
    expect(el("meta-audio")).to_contain_text("Recording")
    p.wait_for_timeout(600)
    click("endRec")
    infer()
    click("clear-audio")
    el("file-audio").set_input_files(folder / "input.wav")
    infer()
    click("sample")
    tone = infer()
    if cues:
        assert not tone["estimate"]["estimated_signals"]["category"]
    click("nav-multi")
    click("sample")
    infer()
    click("enable-video")
    el("file-video").set_input_files(folder / "clip.webm")
    assert len(infer()["requested"]) == 3
    click("nav-video")
    el("file-video").set_input_files(folder / "clip.webm")
    click("run")
    click("hold")
    expect(el("progressText")).to_contain_text("Paused")
    click("hold")
    click("cancel")
    expect(el("resultState")).to_have_text("Cancelled")
    p.wait_for_timeout(400)
    assert infer()["media"]["video"]["selected"] == 30
    for width in (1366, 900, 390, 320):
        p.set_viewport_size(dict(width=width, height=820))
        for key in (
            "overview",
            "live",
            "vision",
            "audio",
            "video",
            "multi",
            "history",
            "model",
            "diagnostics",
            "settings",
        ):
            if width <= 1060:
                click("menu")
            click("nav-" + key)
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
                width,
                key,
            )
            if key == "live" and width == 390:
                p.screenshot(path=folder / "mobile.png", full_page=True)
            if key == "diagnostics":
                click("doctor")
                expect(el("modal")).to_be_visible()
                click("close")
    click("menu")
    click("nav-history")
    click("record0")
    click("close")
    click("clearHistory")
    expect(el("records")).to_contain_text("No analyses")
    assert p.evaluate(
        "!localStorage.length && !sessionStorage.length && !document.cookie"
    )
    p.context.set_offline(True)
    expect(el("connection")).to_have_text("Disconnected")
    p.context.set_offline(False)
    expect(el("connection")).to_have_text("Backend connected")
    assert not errors, errors
    if len(sys.argv) > 2:
        from subprocess import PIPE, Popen
        from tempfile import TemporaryDirectory

        with (
            TemporaryDirectory(dir=".") as directory,
            Popen(
                [
                    sys.argv[2],
                    "-c",
                    """import os
import sys
from threading import Thread
from preview.server import Server, Engine
engine=Engine(sys.argv[1],test_fixtures=True)
with Server(0,engine) as server:
    Thread(target=server.serve_forever).start()
    print('http://'+server.host,flush=True)
    sys.stdin.readline()
    server.shutdown()
engine.close()
""",
                    "tests/models/registry",
                ],
                stdin=PIPE,
                stdout=PIPE,
                text=True,
            ) as process,
        ):
            try:
                address = process.stdout.readline().strip().split()[-1]
                assert address.startswith("http://127.0.0.1:")
                missing = browser.new_page()
                missing.goto(address)
                expect(missing.locator("#models")).to_contain_text("2 / 2 test")
                missing.click("#sample")
                with missing.expect_response(
                    lambda r: (
                        r.url == address + "/api/infer" and r.request.method == "POST"
                    )
                ) as result:
                    missing.click("#run")
                response = result.value.json()
                label = response["estimate"]["modalities"]["vision"]["evidence"][0][
                    "prediction"
                ]["label_id"]
                expect(missing.locator("#answer")).to_contain_text(
                    label.replace("_", " ").capitalize()
                )
                print("Fixture only", label, response["backend_ms"])
                for file, expected in [
                    ("unknown.png", "Unknown"),
                    ("frame.png", "Insufficient evidence"),
                ]:
                    missing.click("#clear-vision")
                    missing.set_input_files("#file-vision", folder / file)
                    missing.click("#run")
                    expect(missing.locator("#answer")).to_contain_text(expected)
                missing.close()
            finally:
                process.stdin.close()
                process.wait(timeout=8)
    browser.close()
    b = pw.chromium.launch(args=["--use-fake-device-for-media-stream"])
    p = b.new_page()
    p.context.grant_permissions([], origin=URL)
    p.goto(URL)
    click("startCam")
    expect(el("error")).to_contain_text("permission denied")
    click("nav-audio")
    click("record")
    expect(el("error")).to_contain_text("permission denied")
    b.close()
    print("Browser flow passed")
