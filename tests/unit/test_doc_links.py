import pytest

from scripts.verify import verify_links


def test_verify_links_ignores_installed_docs_but_checks_workspace(tmp_path):
    sdk = tmp_path / "sdks" / "javascript"
    dep = sdk / "node_modules" / "typescript"
    dep.mkdir(parents=True)
    (dep / "README.md").write_text("[External doc](unbundled.md)")
    (tmp_path / "README.md").write_text("[Contact](mailto:team@example.org)")
    doc = sdk / "README.md"
    doc.write_text("[Root](../../README.md#overview)")
    assert verify_links(tmp_path) == 2
    doc.write_text("[Missing](missing.md)")
    with pytest.raises(SystemExit, match="missing.md"):
        verify_links(tmp_path)
