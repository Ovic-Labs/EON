"""Run a real preview and a temporary TLS EMS store with generated speech."""

import os
import secrets
import ssl
import sys
from pathlib import Path
from subprocess import PIPE, Popen
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from preview.browser_audio import SPEECH, infer, open_audio

from .helpers import host, running
from .test_boundary import issue_certificate


def main():
    with TemporaryDirectory(dir="build") as tmp, host() as (reader, clients, server, _):
        chain, private = issue_certificate(Path(tmp))
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(chain, private)
        pair = secrets.token_urlsafe(32)
        with (
            running(server.service, list(server.directory.entries), tls=tls) as secure,
            Popen(
                [
                    sys.argv[1],
                    "-u",
                    "-m",
                    "preview",
                    "--port",
                    "0",
                    "--ems-url",
                    f"https://127.0.0.1:{secure.server_port}",
                    "--ems-ca",
                    str(chain),
                ],
                env=dict(
                    os.environ,
                    EMS_ERS_TOKEN=clients["ERS"]._token,
                    ERS_EMS_PAIRING_KEY=pair,
                ),
                stdout=PIPE,
                text=True,
            ) as child,
        ):
            try:
                line = child.stdout.readline()
                assert line.startswith("ERS Live Preview "), line
                base = line.split()[-1].rstrip("/")
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(
                        args=[
                            "--use-fake-ui-for-media-stream",
                            "--use-fake-device-for-media-stream",
                            "--use-file-for-fake-audio-capture=" + str(SPEECH),
                        ]
                    )
                    page = open_audio(browser, base)
                    page.set_input_files("#file-audio", SPEECH)
                    result = infer(page, base)
                    assert result["estimate"]["status"] == "SUCCESS", result[
                        "estimate"
                    ]["status"]
                    assert not list(reader.memories())
                    page.click("#chooseMemory")
                    for width in (1366, 900, 390, 320):
                        page.set_viewport_size(dict(width=width, height=820))
                        assert page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth"
                        ), width
                    page.click("#saveMemory")
                    expect(page.locator("#memoryNote")).to_contain_text(
                        "Check the pairing key"
                    )
                    assert not list(reader.memories())
                    page.fill("#memoryKey", pair)
                    page.click("#saveMemory")
                    expect(page.locator("#memoryNote")).to_contain_text(
                        "saved as uncertain"
                    )
                    expect(page.locator("#memoryKey")).to_have_value("")
                    (row,) = reader.memories()
                    assert row["source_event_id"] == result["id"]
                    assert not list(clients["foreign"].memories())
                    rid = reader.call("request_deletion", memory_id=row["memory_id"])[
                        "deletion_id"
                    ]
                    assert (
                        reader.call("execute_deletion", deletion_id=rid)["status"]
                        == "COMPLETED"
                    )
                    assert not list(reader.memories())
                    page.click("#clear-audio")
                    page.click("#startStream")

                    def window():
                        response = page.wait_for_event(
                            "response",
                            predicate=lambda r: r.url.endswith("/stream/infer"),
                            timeout=18000,
                        )
                        assert response.status == 200
                        data = response.json()
                        expect(page.locator("#answer")).to_contain_text(data["id"])
                        return data

                    for _ in range(8):
                        current = window()
                        if current["estimate"]["status"] == "SUCCESS":
                            break
                    else:
                        raise AssertionError("No eligible live speech window")
                    page.click("#chooseMemory")
                    selected = page.locator("#memoryChoice").inner_text()
                    assert current["id"][:8] in selected
                    other = window()
                    assert other["id"] != current["id"]
                    assert page.locator("#memoryChoice").inner_text() == selected
                    page.fill("#memoryKey", pair)
                    page.click("#saveMemory")
                    expect(page.locator("#memoryNote")).to_contain_text(
                        current["id"][:8] + " saved as uncertain"
                    )
                    page.click("#stopStream")
                    (saved,) = reader.memories()
                    assert saved["source_event_id"] == current["id"]
                    print(
                        "Continuous generated speech and stable selection across windows passed"
                    )
                    browser.close()
                    print(
                        "CPU speech -> preview -> explicit TLS save -> scoped read -> deletion passed"
                    )
            finally:
                child.terminate()
                child.wait(timeout=10)


if __name__ == "__main__":
    main()
