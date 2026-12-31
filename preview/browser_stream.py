"""Automated Chromium virtual-device checks. Never open the physical microphone."""

from playwright.sync_api import expect, sync_playwright

from .browser_audio import BASE, open_audio


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            args=[
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
            ]
        )
        p = open_audio(browser, BASE)
        errors = []
        p.on("pageerror", lambda exc: errors.append(str(exc)))
        p.evaluate("""()=>{
        const get = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
        navigator.mediaDevices.getUserMedia=async opts=>{
          const stream=await get(opts);
          window.track=stream.getAudioTracks()[0];
          return stream;
        };
        }""")
        responses = []
        p.on(
            "response",
            lambda r: responses.append(r) if r.url.endswith("/stream/infer") else None,
        )
        assert p.evaluate("typeof track==='undefined'")
        for width in [1366, 900, 390, 320]:
            p.set_viewport_size(dict(width=width, height=820))
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
        p.click("#startStream")
        p.wait_for_function("() => window.track?.readyState === 'live'", timeout=12000)
        expect(p.locator("#micState")).to_have_text("Streaming")
        for _ in range(3):
            p.wait_for_event(
                "response", predicate=lambda r: r.url.endswith("/stream/infer")
            )
        expect(p.locator("#streamStatus")).to_contain_text("Listening")
        print("Virtual input", p.locator("#liveCounts").inner_text())
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        with p.expect_response(lambda r: r.url.endswith("/stream/stop")) as stopped:
            p.click("#stopStream")
        assert stopped.value.status == 200 and p.evaluate("track.readyState==='ended'")
        assert not p.is_visible("#media-audio")
        times = []
        for response in responses:
            assert response.status == 200
            d = response.json()
            row = d["estimate"]["modalities"]["audio"]["evidence"][0]
            assert row["status"] == "INSUFFICIENT_EVIDENCE" and not row["scores"]
            assert d["media"]["audio"]["processed_media"]["sample_count"] == 32000
            times.append(row["timestamp_us"])
        assert len(times) >= 3 and all(
            b - a >= 1000000 for a, b in zip(times, times[1:], strict=False)
        )
        print("Monotonic windows, tone exclusion, stop and track release passed", times)
        p.click("#startStream")
        p.wait_for_function("() => window.track?.readyState === 'live'", timeout=12000)
        expect(p.locator("#micState")).to_have_text("Streaming")
        p.evaluate("track.dispatchEvent(new Event('ended'))")
        expect(p.locator("#micState")).to_have_text("Disconnected")
        assert p.evaluate("track.readyState==='ended'")
        p.click("#startStream")
        p.wait_for_function("() => window.track?.readyState === 'live'", timeout=12000)
        expect(p.locator("#micState")).to_have_text("Streaming")
        p.reload()
        expect(p.locator("#micState")).to_have_text("Idle")
        assert not errors, errors
        browser.close()
        print("Disconnect, fresh session, no auto-restart and responsive views passed")
        b = pw.chromium.launch(args=["--use-fake-device-for-media-stream"])
        page = open_audio(b, BASE)
        page.context.grant_permissions([], origin=BASE)
        page.click("#startStream")
        expect(page.locator("#permission")).to_have_text("Denied")
        assert page.is_visible("#startStream")
        b.close()
        print("Denied permission passed")


if __name__ == "__main__":
    main()
