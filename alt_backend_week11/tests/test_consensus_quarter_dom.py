import pytest

from hynix_nowcast import consensus_fetcher

playwright_api = pytest.importorskip("playwright.sync_api")
PlaywrightTimeoutError = playwright_api.TimeoutError


HEADERS = (
    "<thead><tr><th>재무연월</th><th>매출액 (억원)</th>"
    "<th>주재무제표</th></tr></thead>"
)
ANNUAL_ROWS = (
    "<tr><td>2030.12(E)</td><td>123,456.78</td><td>IFRS연결</td></tr>"
    "<tr><td>2029.12(A)</td><td>100,000</td><td>IFRS연결</td></tr>"
)
QUARTER_ROWS = (
    "<tr><td>2030.09(E)</td><td>110,000.20</td><td>IFRS연결</td></tr>"
    "<tr><td>2030.06(A)</td><td>90,000</td><td>IFRS연결</td></tr>"
)


@pytest.fixture(scope="module")
def local_chrome():
    manager = playwright_api.sync_playwright().start()
    try:
        browser = manager.chromium.launch(channel="chrome", headless=True)
    except playwright_api.Error as exc:
        manager.stop()
        pytest.skip(f"System Chrome is unavailable for local DOM tests: {type(exc).__name__}")
    try:
        yield browser
    finally:
        browser.close()
        manager.stop()


@pytest.fixture
def local_page(local_chrome):
    context = local_chrome.new_context()
    page = context.new_page()
    try:
        yield page
    finally:
        context.close()


def _fixture_html(mode: str, *, initial_quarterly: bool = False) -> str:
    initial_rows = QUARTER_ROWS if initial_quarterly else ANNUAL_ROWS
    return f"""
    <html>
      <body>
        <p>(A)는 실적, (E)는 컨센서스</p>
        <section>
          <h2>주가 &amp; 컨센서스</h2>
          <div id="widget">
            <div class="tabs"><a id="quarter" href="#">분기</a></div>
            <table id="target">{HEADERS}<tbody>{initial_rows}</tbody></table>
          </div>
        </section>
        <table id="unrelated"><tbody><tr><td>연간 자료</td></tr></tbody></table>
        <script>
          window.quarterClicks = 0;
          const quarterRows = {QUARTER_ROWS!r};
          const mode = {mode!r};
          document.querySelector("#quarter").addEventListener("click", event => {{
            event.preventDefault();
            window.quarterClicks += 1;
            const update = () => {{
              if (mode === "tbody") {{
                document.querySelector("#target tbody").innerHTML = quarterRows;
              }} else if (mode === "replace") {{
                document.querySelector("#target").outerHTML =
                  `<table id="target">{HEADERS}<tbody>${{quarterRows}}</tbody></table>`;
              }} else if (mode === "unrelated") {{
                document.querySelector("#unrelated tbody").innerHTML =
                  "<tr><td>2030.03(E)</td></tr>";
              }}
            }};
            if (mode === "delayed_replace") {{
              window.setTimeout(() => {{
                document.querySelector("#target").outerHTML =
                  `<table id="target">{HEADERS}<tbody>${{quarterRows}}</tbody></table>`;
              }}, 100);
            }} else if (mode !== "none") {{
              update();
            }}
          }});
        </script>
      </body>
    </html>
    """


def test_local_dom_reads_updated_content_in_same_table(local_page):
    local_page.set_content(_fixture_html("tbody"))

    result = consensus_fetcher._read_quarter_table(local_page)

    assert result["clicked"] is True
    assert result["rows"][0]["period_label"] == "2030.09(E)"
    assert local_page.evaluate("window.quarterClicks") == 1


def test_local_dom_reacquires_replaced_table(local_page):
    local_page.set_content(_fixture_html("replace"))

    result = consensus_fetcher._read_quarter_table(local_page)

    assert result["clicked"] is True
    assert result["table"].get_attribute("id") == "target"
    assert result["rows"][0]["period_label"] == "2030.09(E)"


def test_local_dom_waits_for_delayed_table_replacement(local_page):
    local_page.set_content(_fixture_html("delayed_replace"))

    result = consensus_fetcher._read_quarter_table(local_page)

    assert result["clicked"] is True
    assert result["rows"][0]["period_label"] == "2030.09(E)"


def test_local_dom_does_not_click_when_quarter_view_is_already_valid(local_page):
    local_page.set_content(_fixture_html("none", initial_quarterly=True))

    result = consensus_fetcher._read_quarter_table(local_page)

    assert result["clicked"] is False
    assert result["rows"][0]["period_label"] == "2030.09(E)"
    assert local_page.evaluate("window.quarterClicks") == 0


def test_local_dom_requires_the_ae_explanation(local_page):
    html = _fixture_html("none", initial_quarterly=True).replace(
        "<p>(A)는 실적, (E)는 컨센서스</p>",
        "",
    )
    local_page.set_content(html)

    with pytest.raises(consensus_fetcher._FetchFailure, match="원문 설명"):
        consensus_fetcher._read_quarter_table(local_page)

    assert local_page.evaluate("window.quarterClicks") == 0


def test_local_dom_times_out_when_target_table_does_not_update(
    local_page, monkeypatch
):
    monkeypatch.setattr(consensus_fetcher, "TABLE_UPDATE_TIMEOUT_MS", 250)
    local_page.set_content(_fixture_html("none"))

    with pytest.raises(PlaywrightTimeoutError):
        consensus_fetcher._read_quarter_table(local_page)

    assert local_page.evaluate("window.quarterClicks") == 1


def test_local_dom_ignores_changes_to_an_unrelated_table(local_page, monkeypatch):
    monkeypatch.setattr(consensus_fetcher, "TABLE_UPDATE_TIMEOUT_MS", 250)
    local_page.set_content(_fixture_html("unrelated"))

    with pytest.raises(PlaywrightTimeoutError):
        consensus_fetcher._read_quarter_table(local_page)

    assert local_page.locator("#unrelated").inner_text() == "2030.03(E)"
    assert local_page.locator("#target").inner_text().find("2030.03(E)") == -1
