"""화면 테스트 AP01~AP04 (Streamlit AppTest).

업로드 위젯은 AppTest로 파일을 넣을 수 없어, 같은 폴더의 samples/exports_normal.csv를 돌려주는 가짜로 바꾼
작은 감싸개 스크립트로 app.py를 실행한다. data 폴더는 tmp_path 복사본을 쓴다 (ALT_DATA_DIR).
backend는 가져올 때 data 폴더를 정하므로, 실행 동안만 backend와 hynix_nowcast를 새로 가져오고 끝나면 되돌린다.
"""

import ast
import re
import shutil
import sys
import textwrap

import pytest

import backend

ALT_DIR = backend.Path(backend.__file__).resolve().parent
REPORTS_HEADER = "quarter,broker,published_date,report_revenue_krw,key_point,source_url,recorded_by,checked_by\n"
MULTI_ROWS = (
    "2026Q3,A증권,2026-09-20,101000000000000,HBM 출하 증가,https://example.com/a1,user_a,user_b\n"
    "2026Q3,B증권,2026-10-10,99000000000000,서버 DRAM 강세,https://example.com/b1,user_a,user_b\n"
    "2026Q3,C증권,2026-10-20,250000000000000,단위 착오 예시,https://example.com/c1,user_a,확인필요\n"
    "2026Q3,A증권,2026-10-30,104600000000000,실적 발표 뒤 해설,https://example.com/a2,user_a,user_b\n"
)


def _run_app(tmp_path, monkeypatch, reports_text=None, quarter=None):
    from streamlit.testing.v1 import AppTest

    data = tmp_path / "data"
    data.mkdir()
    for name in ("actuals.csv", "fx.csv", "consensus.csv", "reports.csv"):
        shutil.copy(ALT_DIR / "data" / name, data / name)
    shutil.copytree(ALT_DIR / "data" / "transcripts", data / "transcripts")
    if reports_text is not None:
        (data / "reports.csv").write_text(reports_text, encoding="utf-8")
    wrapper = tmp_path / "app_wrapper.py"
    wrapper.write_text(textwrap.dedent(f"""
        import io
        import sys

        sys.path.insert(0, {str(ALT_DIR)!r})
        import streamlit as st


        class _Upload(io.BytesIO):
            name = "exports_normal.csv"

            def __init__(self, content):
                super().__init__(content)
                self.size = len(content)


        _content = open({str(ALT_DIR / "samples" / "exports_normal.csv")!r}, "rb").read()
        st.file_uploader = lambda *args, **kwargs: _Upload(_content)
        exec(compile(open({str(ALT_DIR / "app.py")!r}, encoding="utf-8").read(), "app.py", "exec"))
    """), encoding="utf-8")
    monkeypatch.setenv("ALT_DATA_DIR", str(data))
    monkeypatch.setenv("USE_MOCK", "true")
    saved = {name: module for name, module in sys.modules.items()
             if name == "backend" or name.startswith("hynix_nowcast")}
    for name in saved:
        del sys.modules[name]
    try:
        app = AppTest.from_file(str(wrapper), default_timeout=180).run()
        if quarter is not None:
            app.sidebar.selectbox(key="forecast_quarter").set_value(quarter).run()
    finally:
        for name in [name for name in sys.modules if name == "backend" or name.startswith("hynix_nowcast")]:
            del sys.modules[name]
        sys.modules.update(saved)
    return app


def _dataframe_with(app, column):
    frames = [frame.value for frame in app.dataframe if column in frame.value.columns]
    assert frames, f"'{column}' 열이 있는 표 없음"
    return frames[0]


def test_ap01_current_quarter_screen(tmp_path, monkeypatch):
    """2026Q4: 컨센서스 그래프와 기록 표는 FQ1 기간(16일치), 리포트 구역은 저장소의 증권사별 최신 건.
    '확인' 열은 원문 대조 전(checked_by 확인필요) 행이 있을 때만 생긴다."""
    repo_rows = (ALT_DIR / "data" / "reports.csv").read_text(encoding="utf-8").splitlines()[1:]
    q4_rows = [line for line in repo_rows if line.startswith("2026Q4,")]
    q4_brokers = {line.split(",")[1] for line in q4_rows}
    n = len(q4_brokers)
    q4_pending = any(line.rsplit(",", 1)[-1] == "확인필요" for line in q4_rows)
    app = _run_app(tmp_path, monkeypatch)
    assert not app.exception
    assert {"② 컨센서스 비교", "③ 증권사 리포트 종합"} <= {header.value for header in app.subheader}
    records = _dataframe_with(app, "기준일")
    assert len(records) == 16 and records["기준일"].iloc[0] == "2026-10-28"
    captions = "\n".join(caption.value for caption in app.caption)
    assert "자료 마지막 날 2026-11-18" in captions and f"증권사별 최신 추정 {n}건" in captions
    reports = _dataframe_with(app, "핵심 포인트")
    assert len(reports) == n
    assert ("확인" in reports.columns) == q4_pending  # 저장소 리포트는 모두 원문 대조 완료면 열 없음
    metrics = {metric.label: metric.value for metric in app.metric}
    assert metrics["리포트"] == f"{n}건" and metrics["판정"] in {"상회 전망", "부합", "하회 전망"}
    keys = [button.key for button in list(app.button) + list(app.sidebar.button)]
    assert "reports_collect_now" not in keys  # 자동 수집 버튼 없음 (수기 정리 방식)


def test_ap02_past_quarter_with_uploaded_rows(tmp_path, monkeypatch):
    """다른 분기 행을 올리면 같은 화면이 그 분기로 동작한다 (발표 뒤 리포트 제외, 숫자 점검)."""
    # 저장소 reports.csv에서 2026Q3 행은 빼고 가상 행만 쓴다 (저장소에 실제 2026Q3 리포트가 늘어도 같은 결과)
    repo_lines = (ALT_DIR / "data" / "reports.csv").read_text(encoding="utf-8").splitlines(keepends=True)
    reports = "".join(line for line in repo_lines if not line.startswith("2026Q3,")) + MULTI_ROWS
    app = _run_app(tmp_path, monkeypatch, reports_text=reports, quarter="2026Q3")
    assert not app.exception
    captions = "\n".join(caption.value for caption in app.caption)
    assert "실적 발표(2026-10-28) 전날 2026-10-27까지 발간된 리포트 (발표 뒤 발간 1건 제외)" in captions
    table = _dataframe_with(app, "핵심 포인트")
    assert len(table) == 3 and "점검" in table.columns
    markdown = "\n".join(block.value for block in app.markdown)
    assert "실적 104.6조 원 대비 리포트 평균 오차" in markdown and "숫자 점검 필요 1건: C증권" in markdown


def test_ap03_broken_reports_file_keeps_other_sections(tmp_path, monkeypatch):
    """reports.csv가 계약을 어기면 리포트 구역만 오류를 보여 주고 컨센서스 구역은 그대로 그린다."""
    app = _run_app(tmp_path, monkeypatch, reports_text=REPORTS_HEADER.strip() + ",목표주가\n")
    assert not app.exception
    errors = "\n".join(error.value for error in app.error)
    shown = re.sub(r"\\(.)", r"\1", errors)  # 예외 문장은 _md_plain으로 이스케이프되므로 화면에 보이는 글자로 비교한다
    assert "리포트 파일 읽기 실패" in errors and "허용되지 않은 열: 목표주가" in shown
    assert "--check-reports" in errors
    assert "판정" in {metric.label for metric in app.metric}
    assert len(_dataframe_with(app, "기준일")) == 16


def _broad_handlers(path):
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.ExceptHandler):
            continue
        names = ["(bare)"] if node.type is None else [getattr(node.type, "id", "")]
        if {"Exception", "BaseException", "(bare)"} & set(names):
            found.append(f"{path.name}:{node.lineno}")
    return found


def _run_order_guard_handlers(path):
    """app.py 맨 아래 실행 순서를 감싼 최상위 try의 except Exception (보안 체크리스트 7-a로 허용한 한 곳).

    최상위 try여야 하고, try 본문이 load_upload() 호출로 시작해야 한다. 처리부는 다시 raise하지 않는다.
    """
    allowed = []
    for node in ast.parse(path.read_text(encoding="utf-8")).body:  # 모듈 최상위 문장만 본다
        if not isinstance(node, ast.Try) or not node.body:
            continue
        first = node.body[0]
        call = getattr(first, "value", None)
        if not (isinstance(call, ast.Call) and getattr(call.func, "id", "") == "load_upload"):
            continue
        for handler in node.handlers:
            if getattr(handler.type, "id", "") == "Exception" and not any(
                isinstance(sub, ast.Raise) for sub in ast.walk(handler)
            ):
                allowed.append(f"{path.name}:{handler.lineno}")
    return allowed


def test_ap04_static_rules():
    """except Exception 없음(실행 순서 구역 한 곳만 예외), use_container_width 없음, 자동 수집 코드와 PDF 의존성 없음."""
    paths = [ALT_DIR / "app.py", ALT_DIR / "backend.py", *sorted((ALT_DIR / "hynix_nowcast").glob("*.py"))]
    allowed = _run_order_guard_handlers(ALT_DIR / "app.py")
    assert len(allowed) == 1, f"실행 순서 구역의 except Exception은 정확히 한 곳이어야 한다: {allowed}"
    assert [hit for path in paths for hit in _broad_handlers(path) if hit not in allowed] == []
    app_text = (ALT_DIR / "app.py").read_text(encoding="utf-8")
    assert "use_container_width" not in app_text
    for removed in ("collect_reports_now", "llm_connection_status", "collect_status", "report_collector"):
        assert removed not in app_text and removed not in (ALT_DIR / "backend.py").read_text(encoding="utf-8")
    assert not (ALT_DIR / "hynix_nowcast" / "report_collector.py").exists()
    requirements = (ALT_DIR / "requirements.txt").read_text(encoding="utf-8")
    assert "pypdf" not in requirements and "openpyxl" in requirements


@pytest.mark.parametrize("module", ["data_loader", "preprocess", "forecaster", "llm_module"])
def test_ap04b_modules_do_not_import_each_other(module):
    """hynix_nowcast 모듈끼리는 import하지 않는다 (흐름은 backend만)."""
    tree = ast.parse((ALT_DIR / "hynix_nowcast" / f"{module}.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
            imported.update(f"{node.module}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    assert not any("hynix_nowcast" in name for name in imported)
