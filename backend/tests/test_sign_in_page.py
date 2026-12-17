from mavo.sign_in_page import CSP, sign_in_page


def test_a_finished_sign_in_says_mavo_connected_and_to_what():
    page = sign_in_page(True, "Notion")
    assert "<h1>Mavo Connected</h1><p>Notion</p>" in page
    assert "background:#000" in page and "color:#fff" in page


def test_a_failed_sign_in_says_so_and_escapes_the_reason():
    page = sign_in_page(False, "Google", "<script>x</script>")
    assert "Not connected" in page
    assert "<script>" not in page and "&lt;script&gt;" in page


def test_the_page_loads_nothing_from_anywhere():
    page = sign_in_page(True, "Slack")
    assert "<script" not in page and "http" not in page.replace("http-equiv", "")
    assert "default-src 'none'" in CSP and "script-src" not in CSP
