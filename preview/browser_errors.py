"""Exercise real failure responses from isolated empty and time-limited servers."""

import sys
from subprocess import PIPE, Popen
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


def main():
    with sync_playwright() as pw, TemporaryDirectory(dir="build") as empty:
        b = pw.chromium.launch()
        for mode in ["missing", "deadline"]:
            with Popen(
                [
                    sys.argv[1],
                    "-c",
                    """import sys
from threading import Thread
from preview.server import Engine,Server
mode=sys.argv[1]
e=Engine(models_dir=sys.argv[2],timeout=1 if mode=='deadline' else 30000)
with Server(0,e) as server:
    Thread(target=server.serve_forever).start()
    print('http://'+server.host,flush=True)
    sys.stdin.readline()
    server.shutdown()
e.close()
""",
                    mode,
                    empty,
                ],
                stdin=PIPE,
                stdout=PIPE,
                text=True,
            ) as server:
                try:
                    base = server.stdout.readline().strip()
                    assert base.startswith("http://127.0.0.1:")
                    page = b.new_page()
                    page.goto(base)
                    expect(page.locator("#models")).to_contain_text(
                        "Models unavailable"
                    )
                    page.click("#nav-vision")
                    page.set_input_files("#file-vision", "build/case-portrait.jpg")
                    with page.expect_response(
                        lambda r, url=base + "/api/infer": (
                            r.url == url and r.request.method == "POST"
                        )
                    ) as res:
                        page.click("#run")
                    d = res.value.json()
                    if mode == "missing":
                        assert (
                            res.value.status == 200
                            and d["estimate"]["status"] == "MODEL_UNAVAILABLE"
                        )
                        assert (
                            d["media"]["vision"]["face_detection"]["status"]
                            == "DETECTOR_UNAVAILABLE"
                        )
                        assert (
                            not d["model_artifact_sha256"]
                            and d["timing"]["vision"]["model_inference_ms"] is None
                        )
                        expect(page.locator("#resultState")).to_have_text(
                            "Model unavailable"
                        )
                    else:
                        assert res.value.status == 408 and d["error"] == "TIMEOUT"
                        expect(page.locator("#error")).to_contain_text("timed out")
                        expect(page.locator("#details")).to_be_disabled()
                    print(mode, res.value.status, "passed")
                    page.close()
                finally:
                    server.stdin.close()
                    server.wait(timeout=10)
        b.close()


if __name__ == "__main__":
    main()
