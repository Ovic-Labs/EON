"""Chromium E2E on local ERS. Only Chromium's file-backed test microphone is used."""

import json
import os
import sys
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from subprocess import PIPE, Popen
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

PORT = int(os.environ.get("ERS_TEST_PORT", "8765"))
BASE = f"http://127.0.0.1:{PORT}"
SPEECH = Path("build/ers-speech.wav").resolve()


@contextmanager
def disposable(port=0):
    """Real service, deliberately empty registry. No mocked HTTP responses."""
    with (
        TemporaryDirectory(dir="build") as empty,
        Popen(
            [
                sys.argv[1],
                "-u",
                "-c",
                """
from preview.server import Server,Engine,Thread
import os
import sys
engine=Engine(models_dir=sys.argv[1])
with Server(int(sys.argv[2]),engine) as s:
    t=Thread(target=s.serve_forever)
    t.start()
    print(s.host)
    held=False
    for line in sys.stdin:
        if line.strip()=="hold":
            engine.lock.acquire()
            held=True
        elif held:
            engine.lock.release()
            held=False
        print("ok")
    if held: engine.lock.release()
    s.shutdown()
    t.join()
engine.close()
""",
                empty,
                str(port),
            ],
            stdin=PIPE,
            stdout=PIPE,
            text=True,
        ) as child,
    ):

        def command(s):
            child.stdin.write(s + "\n")
            child.stdin.flush()
            assert child.stdout.readline().strip() == "ok"

        try:
            host = child.stdout.readline().strip()
            assert host.startswith("127.0.0.1:")
            yield "http://" + host, command
        finally:
            child.stdin.close()
            child.wait(timeout=15)


def infer(p, base=BASE):
    with p.expect_response(
        lambda r: r.url == base + "/api/infer" and r.request.method == "POST",
        timeout=42000,
    ) as reply:
        p.click("#run")
    response = reply.value
    d = response.json()
    assert response.status == 200 and d["requested"] == ["audio"]
    assert d["id"] == response.headers["x-request-id"]
    expect(p.locator("#answer")).to_contain_text(d["id"])
    expect(p.locator("#resultState")).to_have_text(
        d["estimate"]["status"].replace("_", " ").capitalize()
    )
    return d


def report(d):
    m = d["media"]["audio"]
    e = d["estimate"]
    row = e["modalities"]["audio"]["evidence"][0]
    assert (
        e["status"] == "SUCCESS" and row["prediction"] and row["model_inference_ms"] > 0
    )
    assert not e["estimated_signals"]["probabilities_validated"]
    assert m["processed_media"]["sample_rate"] == 16000
    print(
        json.dumps(
            dict(
                id=d["id"],
                input_sha256=d["input_sha256"]["audio"],
                original=m["original_media"],
                processed=m["processed_media"],
                model=row["model"],
                pin=d["model_artifact_sha256"]["audio"],
                timing=d["timing"]["audio"],
                status=e["status"],
                native=row["prediction"],
                uncertainty=row["uncertainty"],
            )
        )
    )


def open_audio(b, base):
    p = b.new_page()
    p.set_default_timeout(12000)
    p.goto(base + "/#audio")
    expect(p.locator("#audioState")).to_have_text("ONLINE", timeout=10000)
    return p


def retry(p):
    with p.expect_response(
        lambda r: r.url.endswith("/api/infer") and r.request.method == "HEAD"
    ) as head:
        with p.expect_response("**/api/health") as health:
            p.click("#retryConnection")
    assert health.value.status == head.value.status == 200
    instance = health.value.json()["instance"]
    assert head.value.headers["x-ers-instance"] == instance
    expect(p.locator("#audioState")).to_have_text("ONLINE")
    return instance


def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch(
            args=[
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                "--use-file-for-fake-audio-capture=" + str(SPEECH),
            ]
        )
        print("Chromium", b.version)
        errors = []
        p = open_audio(b, BASE)
        p.on("pageerror", lambda e: errors.append(str(e)))
        retry(p)
        expect(p.locator("#permission")).to_have_text("Not requested")
        p.set_input_files("#file-audio", SPEECH)
        d = infer(p)
        report(d)
        assert d["input_sha256"]["audio"] == sha256(SPEECH.read_bytes()).hexdigest()
        expect(p.locator("#answer")).to_contain_text("16000 Hz")
        p.click("#clear-audio")
        with TemporaryDirectory(dir="build") as temp:
            changing = Path(temp) / "change.wav"
            changing.write_bytes(SPEECH.read_bytes())
            p.set_input_files("#file-audio", changing)
            expect(p.locator("#run")).to_be_enabled()
            changing.write_bytes(b"changed")
            p.click("#run")
            expect(p.locator("#error")).to_contain_text("AUDIO_READ")
            expect(p.locator("#audioState")).to_have_text("ONLINE")
            p.click("#clear-audio")
        print("changed file correctly rejected online")
        # Observe the real test track to verify it ends. No stream or samples substituted.
        p.evaluate("""() => {
            const get=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
            navigator.mediaDevices.getUserMedia=async args=>{
              let stream=await get(args);
              window.testTrack=stream.getAudioTracks()[0];
              return stream;
            }
        }""")
        for action in ("cancel", "detach", "save"):
            print("Testing recording", action, flush=True)
            p.click("#record")
            expect(p.locator("#micState")).to_have_text("Recording", timeout=10000)
            expect(p.locator("#permission")).to_have_text("Granted")
            if action == "save":
                p.wait_for_function(
                    """()=>parseFloat(document.querySelector('#meta-audio').textContent.split('·')[1])>=2 || document.querySelector('#micState').textContent!=='Recording'"""
                )
                print(
                    p.inner_text("#micState"),
                    p.inner_text("#meta-audio"),
                    p.inner_text("#error"),
                )
                if p.is_visible("#endRec"):
                    p.click("#endRec")
                expect(p.locator("#media-audio")).to_be_visible()
                p.evaluate("document.querySelector('#media-audio').play()")
                p.evaluate("document.querySelector('#media-audio').pause()")
                d = infer(p)
                report(d)
                expect(p.locator("#answer")).to_contain_text(
                    d["estimate"]["modalities"]["audio"]["evidence"][0]["prediction"][
                        "label_id"
                    ]
                )
            elif action == "cancel":
                p.click("#discardRec")
                expect(p.locator("#media-audio")).to_be_hidden()
            else:
                p.evaluate("testTrack.dispatchEvent(new Event('ended'))")
                expect(p.locator("#error")).to_contain_text("Microphone disconnected")
            assert p.evaluate("testTrack.readyState==='ended'")
        for width in (1366, 900, 390, 320):
            p.set_viewport_size(dict(width=width, height=812))
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
        p.close()
        assert not errors, errors
        print(
            "record, playback, stop, cancel, device-ended event, cleanup, layouts passed"
        )
        p = open_audio(b, BASE)
        p.evaluate("""() => {
            const observer = new MutationObserver(() => {
              if (document.querySelector('#micState').textContent==='Recording') {
                observer.disconnect();
                document.querySelector('#endRec').click();
              }
            });
            observer.observe(document.querySelector('#micState'),{childList:true});
        }""")
        p.click("#record")
        expect(p.locator("#error")).to_contain_text("No audio captured")
        expect(p.locator("#run")).to_be_disabled()
        # Force a real getUserMedia constraint failure with a nonexistent device ID.
        p.evaluate("""() => {
            const get=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
            navigator.mediaDevices.getUserMedia=()=>get({audio:{deviceId:{exact:"missing-ers-device"}}});
        }""")
        p.click("#record")
        expect(p.locator("#error")).to_contain_text("Microphone unavailable")
        p.close()
        print("empty capture and unavailable microphone passed")
        with disposable() as (base, command):
            command("hold")
            p = b.new_page()
            p.goto(base)
            p.click("#nav-audio")
            expect(p.locator("#audioState")).to_have_text("CONNECTING")
            command("release")
            expect(p.locator("#audioState")).to_have_text("ONLINE")
            first = retry(p)
            p.set_input_files("#file-audio", SPEECH)
            assert infer(p, base)["estimate"]["status"] == "MODEL_UNAVAILABLE"
            command("hold")
            p.click("#retryConnection")
            expect(p.locator("#audioState")).to_have_text("RECONNECTING")
            expect(p.locator("#audioFailure")).to_contain_text(
                "HEALTH_TIMEOUT", timeout=10000
            )
            expect(p.locator("#audioState")).to_have_text("ERROR")
            command("release")
            retry(p)
        expect(p.locator("#audioFailure")).to_contain_text(
            "BACKEND_UNAVAILABLE", timeout=11000
        )
        expect(p.locator("#audioState")).to_have_text("OFFLINE")
        expect(p.locator("#run")).to_be_disabled()
        with disposable(int(base.rsplit(":", 1)[1])) as (again, _):
            assert again == base
            assert retry(p) != first
            assert infer(p, again)["estimate"]["status"] == "MODEL_UNAVAILABLE"
            p.close()
        b.close()
        print(
            "model unavailable, real health timeout, refused connection and same-port restart passed"
        )
        b = pw.chromium.launch(args=["--use-fake-device-for-media-stream"])
        p = open_audio(b, BASE)
        p.context.grant_permissions([], origin=BASE)
        p.click("#record")
        expect(p.locator("#permission")).to_have_text("Denied")
        expect(p.locator("#error")).to_contain_text("permission denied")
        b.close()
        print("Permission denied passed")


if __name__ == "__main__":
    main()
