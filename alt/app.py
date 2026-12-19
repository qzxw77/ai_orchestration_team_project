"""알트(ALT) 대시보드: Streamlit 화면.

실행: 저장소 루트에서 streamlit run alt/app.py (또는 alt 폴더 안에서 streamlit run app.py)

이 파일은 처음부터 끝까지 돌아가는 골격이다. 각 구역 함수가 최소한으로 동작하므로
각 담당자는 다른 사람의 구현을 기다리지 않고 자기 함수의 본문만 바꾸면 된다.
각 함수 docstring의 '계약'은 다른 구역이 믿고 쓰는 약속이라, 바꾸려면 팀과 먼저 합의한다.

[팀 규칙]
1. 자기 기능에 필요한 코드는 구역에 상관없이 고칠 수 있다. 기존 코드를 고치면 이전 담당의 리뷰를 받는다.
   def 줄(함수 이름, 매개변수)은 바꾸지 않고, 맨 아래 '실행 순서' 구역에는 자기 구역 호출 한 줄만 더한다.
2. 데이터 가공은 backend 함수 호출로만 한다. 이 파일에서 pandas를 import하지 않는다.
3. 맨 위 import 줄은 여럿이 고치면 충돌이 나므로, 새 import가 필요하면 팀 채팅에 먼저 말한다.
4. 위젯 key와 session_state 키는 자기 구역 접두어로 시작한다: upload_, forecast_, consensus_, reports_, exports_, details_
   (같은 key가 두 번 그려지면 DuplicateWidgetID 오류가 난다)
5. 화면 문장은 개조식으로 쓴다: 핵심을 앞에, 한 줄에 한 가지, 명사형 종결("~ 전망", "~ 필요").
"""

import os

import altair as alt
import streamlit as st

# 배포 사이트(Streamlit Cloud)는 .env 대신 앱 Settings > Secrets에 키를 둔다. backend를 불러오기 전에 환경 변수로 옮긴다
try:
    for _name in ("ANTHROPIC_API_KEY", "USE_MOCK", "LLM_MODEL"):
        if _name in st.secrets and not os.getenv(_name):
            os.environ[_name] = str(st.secrets[_name])
except FileNotFoundError:  # secrets.toml이 없으면(로컬) StreamlitSecretNotFoundError(FileNotFoundError 하위) → .env만 쓴다
    pass

import backend  # noqa: E402

st.set_page_config(page_title="알트(ALT) 기업 매출 분석", layout="wide")
st.title("알트(ALT): 기업 매출 분석 종합 서비스")
st.caption("첫 사례: SK하이닉스 · 생산 거점의 수출 통계로 실적 발표 전에 분기 매출을 예상하고, 증권가 예상과 한 화면에서 비교")
st.caption(backend.DISCLAIMER)

with st.sidebar:
    st.markdown("**분석 대상 기업**")
    st.markdown(
        "- SK하이닉스 (첫 사례)\n"
        "- 생산 거점: 이천시, 청주시\n"
        "- 수출 품목: 메모리 반도체(품목 번호 HS 854232)"
    )
    st.caption("다른 기업 확장 가능: 공장 지역·수출 품목·과거 매출 3가지 필요 (현재 검증: SK하이닉스)")
    st.divider()
    st.markdown("**자료 출처**")
    st.caption(
        "- 증권가 예상 평균: 금융정보업체 FnGuide 집계\n"
        "- 증권사 리포트: 알트 팀이 AI로 요약 후 원문 대조 확인"
    )
    st.divider()


# =============================================================================
# 화면 표시용 용어·문구 도우미 (backend 계약을 바꾸지 않고 표시 문자열만 순화)
# =============================================================================
_COLOR_ALT = "#2563EB"
_COLOR_CONSENSUS = "#D97706"
_COLOR_ACTUAL = "#1F2937"
_COLOR_BROKER = "#94A3B8"

_VERDICT_LABELS = {
    "상회 전망": "예상보다 높음",
    "부합": "예상 수준",
    "하회 전망": "예상보다 낮음",
    "비교 불가": "비교 불가",
}
_VERDICT_BADGE_LABELS = {
    "상회 전망": "예상보다 높음 (상회)",
    "부합": "예상 수준 (부합)",
    "하회 전망": "예상보다 낮음 (하회)",
    "비교 불가": "비교 불가",
}
_ANOMALY_LABELS = {
    "정상": "급등락 없음(정상)",
    "급증": "평소보다 급증",
    "급감": "평소보다 급감",
    "데이터 부족": "판단 불가 (자료 부족)",
}
_CONSISTENCY_LABELS = {
    "일치": "일치",
    "불일치": "불일치",
    "판단불가": "판단 불가",
}
_GLOSSARY_ITEMS = (
    ("증권가 예상 평균 (컨센서스)", "여러 증권사 애널리스트가 내놓은 이번 분기 매출 예상치의 평균"),
    ("알트 예상 매출", "이천·청주 메모리 반도체 수출 통계와 환율로 계산한 분기 매출 예상치"),
    ("예상 범위", "과거 같은 방식으로 계산했을 때 실제 매출 오차의 60%가 들어온 구간"),
    ("수출 대비 매출 배수", "원화로 바꾼 수출액 1원어치가 기업 매출 몇 원으로 이어지는지 보여주는 배수"),
    ("필요한 수출액 (함의 수출)", "증권가나 리포트가 예상한 매출이 나오려면 이천·청주에서 나와야 할 분기 수출 규모"),
    ("회사 전망 (가이던스)", "회사가 지난 분기 실적 발표회(컨퍼런스콜)에서 밝힌 다음 분기 출하·가격 전망"),
    ("깜짝 실적 여부 (서프라이즈)", "실제 매출이 증권가 예상 평균보다 5.3%(과거 증권가 예상 평균 오차율) 넘게 높거나(상회) 낮았던(하회) 경우"),
    ("평균 오차율 (MAPE)", "과거 예상치가 실제 매출과 평균 몇 % 빗나갔는지 나타내는 지표"),
    ("단순 기준", "매 분기 무조건 '예상 수준'이라고만 답했을 때 맞힌 횟수 (알트 성적 비교 기준)"),
)


def _format_quarter_ko(quarter: object) -> str:
    """'2026Q4' 형식의 분기 문자열을 '2026년 4분기'로 바꾼다. 형식이 다르면 그대로 돌려준다."""
    text = str(quarter) if quarter is not None else "-"
    if len(text) == 6 and text[:4].isdigit() and text[4] == "Q" and text[5] in "1234":
        return f"{text[:4]}년 {text[5]}분기"
    return text


def _format_quarter_range_ko(text: str) -> str:
    """'2023Q1~2026Q2' 같은 분기 구간 문자열을 '2023년 1분기~2026년 2분기'로 바꾼다."""
    if "~" in text:
        start, _, end = text.partition("~")
        return f"{_format_quarter_ko(start.strip())}~{_format_quarter_ko(end.strip())}"
    return _format_quarter_ko(text)


def _format_verdict_ko(verdict: object, with_tag: bool = False) -> str:
    """판정 문구를 초보자 친화 표현으로 바꾼다."""
    text = str(verdict) if verdict is not None else "비교 불가"
    mapping = _VERDICT_BADGE_LABELS if with_tag else _VERDICT_LABELS
    return mapping.get(text, text)


def _format_anomaly_ko(anomaly: object) -> str:
    """수출 이상치 판정 문구를 쉬운 표현으로 바꾼다."""
    text = str(anomaly) if anomaly is not None else "확인 불가"
    return _ANOMALY_LABELS.get(text, text)


def _format_consistency_ko(status: object) -> str:
    """가이던스 방향 비교 결과 문구의 띄어쓰기를 통일한다."""
    text = str(status) if status is not None else "판단 불가"
    return _CONSISTENCY_LABELS.get(text, text)


def _format_pct_text(text: object) -> str:
    """기준값 대비 비율에 잘못 쓰인 '%p' 표기를 '%'로 교정한다."""
    return str(text).replace("%p", "%")


def _filter_column_config(table: object, config: dict) -> dict:
    """표에 실제로 존재하는 열에 대한 column_config만 남긴다."""
    columns = set(getattr(table, "columns", ()))
    return {column: setting for column, setting in config.items() if column in columns}


def _render_sidebar_glossary() -> None:
    """사이드바 최하단에 접이식 용어 사전을 한 번만 그린다."""
    with st.sidebar:
        with st.expander("어려운 용어 쉽게 보기"):
            st.markdown("\n".join(f"- **{term}**: {desc}" for term, desc in _GLOSSARY_ITEMS))


# =============================================================================
# A. 업로드와 입력 방어 (담당: 조현모)
# =============================================================================
_SAMPLE_CSV_NAME = "exports_normal.csv"
_SAMPLE_CSV_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "samples", _SAMPLE_CSV_NAME
)
_UPLOAD_FILE_HELP = (
    "- 관세청 시군구별 품목별 수출입실적 원자료(priodTitle, sggNm, expUsdAmt)\n"
    "- 또는 한글 열 이름(기간, 시군구, 수출금액) CSV\n"
    "- 인코딩: UTF-8, cp949(엑셀 기본)"
)


def _request_sample_load() -> None:
    """'예시 데이터로 바로 분석하기' 버튼 클릭 시 다음 실행 시작점에서 예시 CSV를 불러오도록 표시한다."""
    st.session_state.upload_sample_requested = True


def _import_source(source: object, upload_key: tuple[str, int], display_name: str, is_sample: bool) -> None:
    """CSV 소스(업로드 파일 객체 또는 파일 경로)를 기존 backend 파이프라인으로 정제·저장하고 session_state에 보관한다."""
    if st.session_state.upload_key != upload_key or st.session_state.upload_result is None:
        raw = backend.read_uploaded_csv(source)  # UTF-8로 못 읽으면 seek(0) 후 cp949로 다시 읽는다
        imported = backend.import_exports(raw)
        st.session_state.upload_result = {"key": upload_key, "raw": raw, "imported": imported}
        st.session_state.upload_key = upload_key
    st.session_state.upload_display_name = display_name
    st.session_state.upload_is_sample = is_sample


def _load_sample_csv() -> tuple[str, ValueError] | None:
    """저장소의 예시 CSV(samples/exports_normal.csv)를 기존 업로드 파이프라인으로 불러온다."""
    sample_label = f"samples/{_SAMPLE_CSV_NAME}"
    if not os.path.isfile(_SAMPLE_CSV_PATH):
        return (sample_label, ValueError(f"예시 파일 없음: {sample_label} 경로 확인 필요"))
    sample_key = (sample_label, os.path.getsize(_SAMPLE_CSV_PATH))
    try:
        _import_source(_SAMPLE_CSV_PATH, sample_key, sample_label, is_sample=True)
    except ValueError as exc:
        return (sample_label, exc)
    return None


def _render_upload_format_guide() -> None:
    """업로드 전 필요한 CSV 열 형식 안내 표를 접이식(expander)으로 보여 준다."""
    with st.expander("직접 준비한 CSV 파일 형식 보기"):
        st.markdown(
            "- 대상: 생산 거점(이천시, 청주시) 메모리 반도체 월별 수출 CSV\n"
            "- 예시 파일: `samples/exports_normal.csv`\n"
            "- 원자료: 공공데이터포털 '관세청_시군구별 품목별 수출입실적'\n\n"
            "| 필요한 열 | 관세청 원자료 이름 | 한글 이름 예 |\n"
            "|---|---|---|\n"
            "| 월 | priodTitle (예: 2026.08) | 기간, 년월 |\n"
            "| 지역 | sggNm (예: 경기도 이천시) | 시군구, 지역 |\n"
            "| 수출금액 | expUsdAmt (천 달러) | 수출금액, 수출금액(천달러) |\n\n"
            "- 없어도 되는 열: 품목 코드(hsSgn), 수집일(collected_at)"
        )


def load_upload() -> dict:
    """수출 CSV(사용자 업로드 또는 예시 데이터)를 받아 backend로 정제하고, 다른 구역이 쓸 업로드 결과를 돌려준다.

    계약 (B, C, D 구역이 이 모양을 믿고 개발한다):
        반환 dict
            key (tuple): (파일 이름, 파일 크기). 같은 파일인지 알아보는 값
            raw (DataFrame): backend.read_uploaded_csv 결과. 올린 원본 그대로(모든 값 문자열)
            imported (dict): backend.import_exports 결과. exports(DataFrame), raw_rows, clean_rows, added, updated(int)
        업로드 전이거나 처리할 수 없는 파일이면 반환하지 않고 st.stop()으로 멈춘다.

    구현 메모:
        - session_state의 upload_key, upload_result에 마지막으로 처리한 파일의 key와 결과를 둔다.
          위젯을 움직이면 스크립트 전체가 다시 실행되는데, 그때마다 같은 CSV를 다시 정제하고
          data/exports.csv에 다시 저장하지 않기 위해서다. 새 파일(key가 다름)일 때만 정제, 저장한다.
        - '예시 데이터로 바로 분석하기' 버튼은 samples/exports_normal.csv를 기존 read_uploaded_csv -> import_exports
          파이프라인으로 그대로 통과시킨다.
        - 데이터가 로드된 뒤에는 CSV 업로더를 사이드바 접이식 영역으로 옮겨 메인 화면 공간을 확보한다.
        - 처리할 수 없는 파일은 backend가 ValueError로 알린다. 원인과 고치는 방법을 보여 주고 멈춘다.
          그 밖의 예외는 코드 실수일 수 있어 잡지 않는다.
    """
    if "upload_key" not in st.session_state:  # 초기화 관용구: 세션에서 처음 한 번만 만든다
        st.session_state.upload_key = None
        st.session_state.upload_result = None
    if "upload_display_name" not in st.session_state:
        st.session_state.upload_display_name = None
    if "upload_is_sample" not in st.session_state:
        st.session_state.upload_is_sample = False
    if "upload_sample_requested" not in st.session_state:
        st.session_state.upload_sample_requested = False
    if "upload_last_sidebar_key" not in st.session_state:
        st.session_state.upload_last_sidebar_key = None

    pending_error: tuple[str, ValueError] | None = None
    sample_handled = False

    # 1) 예시 데이터 버튼 클릭 처리 (첫 화면·사이드바 버튼 공통, on_click 콜백으로 플래그 설정)
    if st.session_state.upload_sample_requested:
        st.session_state.upload_sample_requested = False
        sample_handled = True
        pending_error = _load_sample_csv()
        # 사이드바 업로더에 이전 파일이 남아 있어도 예시 데이터 선택이 덮어쓰이지 않게 현재 사이드바 파일 key를 기록한다
        existing_sidebar = st.session_state.get("upload_file_sidebar")
        if existing_sidebar is not None:
            st.session_state.upload_last_sidebar_key = (existing_sidebar.name, existing_sidebar.size)

    # 2) 첫 화면 업로더에 방금 파일이 올라온 경우, 렌더링 전에 선처리해 즉시 사이드바 교체 모드로 전환한다
    if st.session_state.upload_result is None and pending_error is None:
        pending_main = st.session_state.get("upload_file")
        if pending_main is not None:
            main_key = (pending_main.name, pending_main.size)
            try:
                _import_source(pending_main, main_key, pending_main.name, is_sample=False)
            except ValueError as exc:
                pending_error = (pending_main.name, exc)

    # 3) 사이드바: 예시 데이터 버튼(항상 노출) + 데이터 로드 후 CSV 교체 업로더(접이식)
    sidebar_uploaded = None
    with st.sidebar:
        st.markdown("**분석 데이터**")
        sidebar_sample_clicked = st.button(
            "예시 데이터로 바로 분석하기",
            key="upload_sample_sidebar",
            on_click=_request_sample_load,
            width="stretch",
            help=f"- 저장소에 포함된 예시 파일(samples/{_SAMPLE_CSV_NAME})로 즉시 분석 실행",
        )
        if sidebar_sample_clicked and not sample_handled:
            sample_handled = True
            pending_error = _load_sample_csv()
        if st.session_state.upload_result is not None:
            with st.expander("직접 준비한 CSV 파일로 교체하기 (최대 5MB)"):
                sidebar_uploaded = st.file_uploader(
                    "시군구별 수출 CSV 업로드",
                    type="csv",
                    key="upload_file_sidebar",
                    help=_UPLOAD_FILE_HELP,
                )
        st.divider()

    # 사이드바 접이식 영역에서 새 파일로 교체한 경우 처리
    if sidebar_uploaded is None:
        st.session_state.upload_last_sidebar_key = None
    elif pending_error is None:
        sidebar_key = (sidebar_uploaded.name, sidebar_uploaded.size)
        if sidebar_key != st.session_state.upload_last_sidebar_key and sidebar_key != st.session_state.upload_key:
            try:
                _import_source(sidebar_uploaded, sidebar_key, sidebar_uploaded.name, is_sample=False)
            except ValueError as exc:
                pending_error = (sidebar_uploaded.name, exc)
            else:
                st.session_state.upload_last_sidebar_key = sidebar_key

    if pending_error is not None and st.session_state.upload_result is not None:
        _render_sidebar_glossary()
        _show_upload_error(*pending_error)
        st.stop()

    # 4) 데이터 로드 전 첫 화면: 예시 데이터 버튼 + CSV 업로더 + 접이식 형식 안내
    if st.session_state.upload_result is None:
        with st.container(border=True):
            st.subheader("분석 시작하기")
            st.markdown(
                "- 별도 파일 준비 없이 **예시 데이터**로 바로 분석 결과를 확인하거나, 직접 준비한 수출 CSV를 업로드\n"
                "- 대상: 생산 거점(이천시, 청주시) 메모리 반도체 월별 수출 자료"
            )
            main_sample_clicked = st.button(
                "예시 데이터로 바로 분석하기",
                type="primary",
                key="upload_sample_main",
                on_click=_request_sample_load,
                width="stretch",
                help=f"- 저장소 예시 파일(samples/{_SAMPLE_CSV_NAME})을 불러와 바로 분석 실행",
            )
            uploaded = st.file_uploader(
                "또는 직접 준비한 시군구별 수출 CSV를 끌어다 놓으세요",
                type="csv",
                key="upload_file",
                help=_UPLOAD_FILE_HELP,
            )
        _render_upload_format_guide()

        if main_sample_clicked and not sample_handled:
            pending_error = _load_sample_csv()

        if pending_error is not None:
            _render_sidebar_glossary()
            _show_upload_error(*pending_error)
            st.stop()

        if st.session_state.upload_result is None:
            if uploaded is None:
                _render_sidebar_glossary()
                st.stop()
            # 테스트 환경 등에서 st.file_uploader가 반환값만 직접 돌려준 경우 처리
            upload_key = (uploaded.name, uploaded.size)
            try:
                _import_source(uploaded, upload_key, uploaded.name, is_sample=False)
            except ValueError as exc:
                _render_sidebar_glossary()
                _show_upload_error(uploaded.name, exc)
                st.stop()

    upload = st.session_state.upload_result
    imported = upload["imported"]
    display_name = st.session_state.upload_display_name or str(upload["key"][0])
    if imported["clean_rows"] == 0:
        stored_note = (
            "- 아래 화면: 이전에 저장된 수출 자료 기준"
            if len(imported["exports"]) > 0
            else "- 저장된 수출 자료도 없음 → 아래 지표와 차트가 비어 있을 수 있음"
        )
        st.warning(
            f"**{_md_plain(display_name)}: 새로 반영된 자료 없음**\n\n"
            "- 원인: 이천시, 청주시 메모리 반도체 수출 행 없음\n" + stored_note
        )
    else:
        source_label = (
            f"예시 데이터 ({_md_plain(display_name)})"
            if st.session_state.upload_is_sample
            else _md_plain(display_name)
        )
        st.caption(
            f"현재 자료: {source_label} · 전체 {imported['raw_rows']:,}행 중 분석에 쓴 행 {imported['clean_rows']:,}행 "
            "· CSV 교체는 사이드바에서 가능"
        )
    return upload


_UPLOAD_ERROR_HINTS = {
    "필수 열 누락": "첫 줄 열 이름에 월(priodTitle 또는 기간·년월), 지역(sggNm 또는 시군구·지역), "
    "수출금액(expUsdAmt 또는 수출금액) 3개 모두 있는지 확인",
    "월 형식 오류": "월 값은 연도 4자리 + 월 (예: 2026.08, 2026-08, 202608)",
    "지역 형식 오류": "지역 열에 '경기도 이천시', '충청북도 청주시' 행이 있는지 확인",
    "빈 파일": "내용 없는 파일 → 내려받기가 끝난 파일인지 확인",
    "인코딩 오류": "엑셀 '다른 이름으로 저장 > CSV UTF-8(쉼표로 분리)'로 다시 저장",
    "CSV 형식 오류": "쉼표로 구분된 CSV인지 확인 (.xlsx 확장자만 바꾼 파일은 읽을 수 없음)",
    "용량 초과": "상한 5MB, 10만 행 → 필요한 기간(예: 최근 2년)과 지역(이천시, 청주시)만 남겨 다시 저장",
    "예시 파일 없음": "저장소의 alt/samples/exports_normal.csv 파일 존재 여부 확인",
}

_MISSING_COLUMN_LABELS = {
    "ym": "월 열(priodTitle 또는 기간·년월)",
    "region": "지역 열(sggNm 또는 시군구·지역)",
    "export_usd": "수출금액 열(expUsdAmt 또는 수출금액)",
}


# 사용자 파일에서 온 글자(파일 이름, 열 이름)를 마크다운 문법이 아닌 글자 그대로 보이게 할 문자 (보안 체크리스트 7-b).
# CommonMark는 모든 ASCII 문장부호의 \ 이스케이프를 허용하므로 보이는 글자는 같다.
# Streamlit 전용 문법(:red[...], :material/...:, $수식$)과 HTML 엔티티(&lt;)도 함께 막는다
_MD_PLAIN_TABLE = str.maketrans(
    {char: "\\" + char for char in "\\`*_{}[]()#+-.!|<>~$:=&"} | {"\n": " ", "\r": " "}
)


def _md_plain(text: object) -> str:
    """사용자 파일에서 온 글자를 마크다운에 넣을 때 링크, 서식이 되지 않게 이스케이프한다. 줄바꿈은 공백으로 바꾼다."""
    return str(text).translate(_MD_PLAIN_TABLE)


def _is_mb_text(text: str) -> bool:
    """'5.5MB', '5MB'처럼 숫자 + MB 형태인지 확인한다."""
    if not text.endswith("MB"):
        return False
    number = text[:-2]
    if not number or number.count(".") > 1:
        return False
    return number.replace(".", "", 1).isascii() and number.replace(".", "", 1).isdigit()


def _format_upload_error_reason(message: str) -> str:
    """backend 업로드 ValueError 메시지를 화면 표시용 개조식 원인 문장으로 정리한다.

    - 필수 열 누락: 내부 열 이름(ym, region, export_usd)을 사용자가 원본 CSV에서 확인할 수 있는 이름으로 바꾼다.
      파일에서 읽은 원본 열 이름에는 _md_plain() 이스케이프를 유지한다 (보안 체크리스트 7-b).
    - 용량 초과: 서술형 문장을 개조식(예: '용량 초과 (5.5MB, 상한 5MB)')으로 통일한다.
    - 그 밖의 오류: 기존과 같이 전체 문장을 _md_plain()으로 이스케이프한다.
    """
    if message.startswith("필수 열 누락:"):
        body = message.removeprefix("필수 열 누락:").strip()
        missing_part, sep, found_part = body.partition(" (원자료 열: ")
        missing_cols = [col.strip() for col in missing_part.split(",") if col.strip()]
        if missing_cols:
            labels = [_MISSING_COLUMN_LABELS.get(col, _md_plain(col)) for col in missing_cols]
            reason = f"필수 열 누락: {', '.join(labels)} 필요"
            if sep:
                found_raw = found_part.removesuffix(")")
                reason += f" (이 파일에서 읽은 열: {_md_plain(found_raw)})"
            return reason

    if message.startswith("용량 초과: 파일 크기 ") and message.endswith("를 넘습니다."):
        body = message.removeprefix("용량 초과: 파일 크기 ").removesuffix("를 넘습니다.")
        size_text, sep, limit_text = body.partition("가 상한 ")
        if sep and _is_mb_text(size_text) and _is_mb_text(limit_text):
            return f"용량 초과 ({size_text}, 상한 {limit_text})"

    if message.startswith("용량 초과: 데이터 행이 상한 ") and message.endswith("을 넘습니다."):
        limit_text = message.removeprefix("용량 초과: 데이터 행이 상한 ").removesuffix("을 넘습니다.")
        digits = limit_text.removesuffix("행").replace(",", "")
        if limit_text.endswith("행") and digits.isascii() and digits.isdigit():
            return f"용량 초과 (데이터 행 상한 {limit_text} 초과)"

    return _md_plain(message)


def _show_upload_error(file_name: str, exc: ValueError) -> None:
    """처리할 수 없는 CSV의 원인 한 줄과 고치는 방법을 보여 준다 (backend 메시지 앞머리로 안내를 고른다).

    파일 이름과 사용자 파일에서 읽은 값(열 이름, 샘플 값)은 _md_plain으로 이스케이프해 글자 그대로 보인다.
    """
    message = str(exc)
    hint = next(
        (text for prefix, text in _UPLOAD_ERROR_HINTS.items() if message.startswith(prefix)),
        "파일 내용과 형식 확인",
    )
    reason = _format_upload_error_reason(message)
    st.error(f"**{_md_plain(file_name)} 처리 실패**\n\n- 원인: {reason}", icon="🚫")
    st.markdown(f"- 고치는 방법: {hint}\n- 이 파일 내용은 저장하지 않음 → 고친 파일을 다시 업로드")


# =============================================================================
# B. 상단 고정 요약 카드 (매출 예측 + AI 핵심 요약 브리프) (담당: 신동훈)
# =============================================================================
def render_forecast(upload: dict) -> dict | None:
    """대상 분기를 고르게 하고 예측을 실행해 상단 고정 '한눈에 보기' 요약 카드와 AI 브리프를 보여 준다.

    계약:
        upload: load_upload()의 반환값
        반환: backend.run_forecast의 결과 dict (E, F, D 구역이 쓴다). 예측을 실행하지 못했으면 None

    구현 메모:
        - 사이드바 selectbox로 대상 분기를 고른다. 목록은 backend.list_target_quarters(),
          기본값은 backend.default_target_quarter()이다.
        - session_state의 forecast_cache_key, forecast_result에 마지막으로 실행한 (업로드 key, 분기)와 결과를 둔다.
          다른 구역의 위젯을 움직여도 스크립트 전체가 다시 실행되는데, 그때마다 run_forecast를 다시 불러
          data/forecasts.csv에 같은 기록이 쌓이고 LLM을 다시 부르지 않기 위해서다.
        - 예측할 수 없는 분기(status가 "ok"가 아님)는 숫자 대신 result["brief"]의 안내 문장을 보여 준다.
        - run_forecast의 ValueError, FileNotFoundError는 st.error로 안내하고 None을 돌려준다.
        - 오류가 나면 보관한 결과도 비워, 다른 위젯을 움직였을 때 예전 숫자가 다시 보이지 않게 한다.
        - 보관한 결과는 data 폴더의 파일이 바뀐 것을 모르므로, 사이드바 '최신 자료로 다시 예측' 버튼으로 새로 실행한다.
    """
    if "forecast_cache_key" not in st.session_state:  # 초기화 관용구: 세션에서 처음 한 번만 만든다
        st.session_state.forecast_cache_key = None
        st.session_state.forecast_result = None

    quarter = _select_forecast_quarter()
    refresh = st.sidebar.button(
        "최신 자료로 다시 예측",
        type="primary",
        key="forecast_refresh",
        width="stretch",
        help="- 확정 매출·환율 자료가 바뀐 경우 새로 계산\n"
        "- 같은 분기는 보관한 결과를 재사용하므로 다시 계산하려면 클릭",
    )
    st.sidebar.divider()

    cache_key = (upload["key"], quarter)
    if st.session_state.forecast_cache_key == cache_key and not refresh:  # 같은 업로드, 같은 분기면 보관한 결과를 쓴다
        result = st.session_state.forecast_result
    else:
        try:
            result = backend.run_forecast(quarter)
        except (ValueError, FileNotFoundError) as exc:
            st.session_state.forecast_cache_key = None  # 예전 결과가 다시 보이지 않게 비운다
            st.session_state.forecast_result = None
            _show_forecast_error(quarter, exc)
            return None
        st.session_state.forecast_cache_key = cache_key
        st.session_state.forecast_result = result

    if result["status"] != "ok":
        st.warning(f"**{_format_quarter_ko(quarter)} 매출 예상 불가**\n\n- {result['brief']}")
        if result["status"] == "no_data":
            st.caption("- 수출 CSV를 올렸는데도 이 안내가 보이면 환율 자료(data/fx.csv) 확인 필요")
        return result

    consensus_view = _load_consensus_view(result, show_errors=False)
    _show_forecast_summary_card(result, consensus_view)
    return result


def _select_forecast_quarter() -> str:
    """사이드바에서 대상 분기를 고르게 하고 고른 분기("YYYYQn")를 돌려준다."""
    quarters = backend.list_target_quarters()
    default = backend.default_target_quarter()
    index = quarters.index(default) if default in quarters else 0
    return st.sidebar.selectbox(
        "대상 분기 (매출을 예상할 분기)",
        quarters,
        index=index,
        format_func=_format_quarter_ko,
        key="forecast_quarter",
        help="- 선택 가능: 수출 자료가 있는 분기 + 진행 중인 분기\n"
        "- 기본값: 이천시·청주시 수출이 모두 집계된 가장 최근 달의 분기",
    )


def _is_real_number(value: object) -> bool:
    """bool이 아닌 유한한 숫자(int, float)인지 확인한다."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) != float("inf")


def _reliability_banner_info(result: dict, consensus_view: dict | None) -> tuple[bool, str]:
    """상단 요약 카드의 신뢰도·한계 안내 배너 문구와 주의 강조(warning) 여부를 만든다."""
    forecast = result.get("forecast") or {}
    months = forecast.get("months_available")
    has_months = isinstance(months, int) and not isinstance(months, bool)

    band_width = None
    wide_band = False
    if consensus_view is not None:
        comparison = consensus_view.get("comparison") or {}
        if _is_real_number(comparison.get("band_width_pctp")):
            band_width = float(comparison["band_width_pctp"])
        wide_band = bool(comparison.get("wide_band"))

    if band_width is None:
        est = forecast.get("estimate_krw")
        low = forecast.get("lower_krw")
        high = forecast.get("upper_krw")
        if _is_real_number(est) and _is_real_number(low) and _is_real_number(high) and est > 0:
            band_width = float((high - low) / est * 100.0)
            wide_band = band_width > 30.0

    band_method = forecast.get("band_method")
    half_width = forecast.get("band_half_width_pct")
    error_count = forecast.get("band_error_count")
    has_error_count = isinstance(error_count, int) and not isinstance(error_count, bool) and error_count > 0
    if band_method == "past_error" and _is_real_number(half_width):
        if has_error_count:
            basis = f"과거 {error_count}개 분기 오차(±{float(half_width):.1f}%) 기반"
        else:
            basis = f"과거 오차(±{float(half_width):.1f}%) 기반"
    elif band_method == "ratio_range":
        basis = "과거 4개 분기 수출 대비 매출 배수 범위 기반"
    else:
        basis = "과거 오차 기반"

    is_caution = (has_months and months <= 1) or wide_band
    parts: list[str] = []
    if has_months:
        if months < 3:
            parts.append(f"분기 3개월 중 {months}개월 수출만 반영 (남은 {3 - months}개월은 월평균 보정)")
        else:
            parts.append("분기 3개월 수출 모두 반영")
    if band_width is not None:
        if wide_band:
            parts.append(f"예상 범위 폭이 예상 매출의 {band_width:.1f}%로 넓음 (30% 초과)")
        else:
            parts.append(f"예상 범위 폭은 예상 매출의 {band_width:.1f}%")
    parts.append(f"산출 근거: {basis}")

    body = " · ".join(parts)
    if is_caution:
        return True, f"**분석 신뢰도·한계 (주의):** {body} → 불확실성이 크므로 단독 판단보다 보조 참고용"
    return False, f"**분석 신뢰도·한계:** {body}"


def _format_guidance_comparison(result: dict) -> str:
    """회사 전망(가이던스)과 방향 비교 결과 및 '판단 불가' 구체 사유를 한 줄 문자열로 만든다."""
    consistency = result.get("consistency") or {}
    guidance = result.get("guidance") or {}
    status = consistency.get("status") or (result.get("facts") or {}).get("consistency")
    label = _format_consistency_ko(status)

    if status == "판단불가" or label == "판단 불가":
        reason = _guidance_unknown_reason(result, guidance, consistency)
        return f"**{label}** ({reason})"

    f_dir = consistency.get("forecast_direction")
    g_dir = consistency.get("guidance_direction")
    if f_dir and g_dir:
        return f"**{label}** (알트 예상 {f_dir} · 회사 전망 {g_dir})"
    return f"**{label}**"


def _guidance_unknown_reason(result: dict, guidance: dict, consistency: dict) -> str:
    """가이던스 방향 비교가 '판단 불가'인 구체 사유를 반환한다."""
    if result.get("transcript_file") is None or guidance.get("status") == "empty_input":
        return "직전 분기 실적발표 자료 없음"
    if guidance.get("status") == "parse_error":
        return "실적발표 자료에서 회사 전망 추출 실패"

    f_dir = consistency.get("forecast_direction")
    g_dir = consistency.get("guidance_direction")
    if f_dir is None:
        return "직전 분기 확정 매출 없어 변화 방향 비교 불가"
    if f_dir == "보합":
        return "알트 예상 매출 변화가 ±2% 이내로 뚜렷한 방향 없음"
    if g_dir is None:
        outlook = guidance.get("price_outlook")
        if outlook == "보합":
            return "회사 가격 전망이 보합이라 상승·하락 방향 비교 불가"
        if outlook in ("언급없음", "NA", None):
            return "회사 발표에 뚜렷한 가격·출하 방향 언급 없음"
        return "회사 발표의 가격 전망과 D램 출하 방향이 엇갈림"
    return "방향 비교에 필요한 정보 부족"


def _show_forecast_summary_card(result: dict, consensus_view: dict | None) -> None:
    """상단 고정 '한눈에 보기' 요약 카드에 핵심 지표 4개, 신뢰도·한계 배너, AI 브리프, 보조 상태를 함께 보여 준다."""
    facts = result["facts"]
    forecast = result.get("forecast") or {}
    quarter_ko = _format_quarter_ko(facts["quarter"])

    verdict_display = "비교 불가"
    verdict_delta = None
    if consensus_view is not None and consensus_view["comparison"]["status"] == "ok":
        verdict_display = _format_verdict_ko(consensus_view["facts"]["verdict"], with_tag=True)
        verdict_delta = f"증권가 평균 {consensus_view['facts']['consensus']}"

    qoq_text = facts["qoq"]
    qoq_delta = f"{qoq_text} (지난 분기 대비)" if qoq_text not in ("-", "확인 불가") else None

    months_available = forecast.get("months_available")
    if isinstance(months_available, int) and not isinstance(months_available, bool):
        months_value = f"3개월 중 {months_available}개월"
    else:
        months_value = facts["months"]

    half_width = forecast.get("band_half_width_pct")
    range_delta = f"과거 오차 ±{float(half_width):.1f}% 적용" if _is_real_number(half_width) else None

    with st.container(border=True):
        st.subheader(
            f"{quarter_ko} 분석 결과 한눈에 보기",
            help="- 생산 거점(이천·청주) 메모리 반도체 수출 통계로 이번 분기 매출을 예상하고 증권가 평균과 비교한 핵심 요약",
        )
        col1, col2, col3, col4 = st.columns([1.05, 1.35, 1.35, 1.0])
        col1.metric(
            "알트 예상 매출",
            facts["estimate"],
            delta=qoq_delta,
            help="- 뜻: 수출 통계와 환율로 계산한 이번 분기 매출 예상치\n"
            "- 계산: 분기 수출 예상 × 수출 대비 매출 배수 × 분기 평균 환율\n"
            "- 배수 규칙: 최근 4개 분기 실적에서 오차가 가장 작았던 방식 자동 적용",
        )
        col2.metric(
            "예상 범위",
            facts["range"],
            delta=range_delta,
            delta_color="off",
            help="- 뜻: 실제 매출이 들어올 가능성이 높은 예상 구간\n"
            "- 해석: 반영된 수출 개월이 적을수록 범위가 넓어짐\n"
            "- 산출: 과거 같은 방식으로 예상했을 때 오차의 60%가 들어온 폭을 양쪽에 적용",
        )
        col3.metric(
            "증권가 예상 대비",
            verdict_display,
            delta=verdict_delta,
            delta_color="off",
            help="- 뜻: 증권사들이 내놓은 매출 예상 평균(컨센서스)과 알트 예상 범위의 비교 결과\n"
            "- 해석: 증권가 평균이 알트 범위 아래면 '예상보다 높음', 범위 안이면 '예상 수준', 위면 '예상보다 낮음'",
        )
        col4.metric(
            "반영된 수출",
            months_value,
            delta="분기 3개월 기준",
            delta_color="off",
            help="- 뜻: 이번 분기 3개월 중 관세청 수출 통계가 공표된 개월 수\n"
            "- 해석: 아직 나오지 않은 달은 지금까지의 월평균으로 보정해 계산\n"
            "- 반영된 달이 적을수록 예상의 불확실성 증가",
        )

        is_caution, reliability_text = _reliability_banner_info(result, consensus_view)
        if is_caution:
            st.warning(reliability_text)
        else:
            st.info(reliability_text)

        brief = result["brief"]
        with st.container(border=True):
            st.markdown(f"**AI 핵심 요약 브리프 ({quarter_ko})**")
            items = [line.strip() for line in brief.splitlines() if line.strip()]
            st.markdown("\n".join(f"- {item}" for item in items).replace("~", "\\~"))
            if brief.startswith("[MOCK]"):
                st.caption("- [MOCK] = 테스트용 고정 문장 예시 (실제 AI 연결 시 자동 생성 문장으로 표시)")
            _show_llm_status(result.get("llm"))

        st.markdown(
            f"- 최근 월 수출: **{_format_anomaly_ko(facts['anomaly'])}**\n"
            f"- 회사 전망과 방향 비교: {_format_guidance_comparison(result)}"
        )

def _show_forecast_error(quarter: str, exc: Exception) -> None:
    """run_forecast가 낸 오류의 원인과 확인할 곳을 보여 준다."""
    quarter_ko = _format_quarter_ko(quarter)
    if isinstance(exc, FileNotFoundError):  # 원문에는 PC의 전체 경로와 영어 문장이 들어 있어 그대로 보여 주지 않는다
        st.error(f"**{quarter_ko} 매출 예측 실패**\n\n- 원인: 확정 분기 매출 파일(data/actuals.csv) 없음", icon="🚫")
        st.markdown("- 확인할 곳: 저장소 `data` 폴더 안 `actuals.csv` 존재·파일 이름")
    else:  # backend의 ValueError 문장은 '필수 열 누락: ...'처럼 한국어 한 줄이다. 파일 값이 섞일 수 있어 서식 없이 보여 준다
        st.error(f"**{quarter_ko} 매출 예측 실패**\n\n- 원인: {_md_plain(exc)}", icon="🚫")
        st.markdown("- 확인할 곳: `data/actuals.csv` 형식, `data/transcripts/` 컨콜 파일 인코딩")
    st.markdown("- 파일 수정 후 사이드바 '최신 자료로 다시 예측' 클릭")


# =============================================================================
# E. 시장 기대 비교 (Must ②: 증권가 예상 평균 비교)
# =============================================================================
_VERDICT_NOTES = {
    "상회 전망": "증권가 예상 평균 < 알트 예상 범위 하한 → 실제 매출이 증권가 예상을 웃돌 가능성",
    "부합": "증권가 예상 평균이 알트 예상 범위 안 → 증권가 예상과 비슷한 실적 가능성",
    "하회 전망": "증권가 예상 평균 > 알트 예상 범위 상한 → 실제 매출이 증권가 예상에 못 미칠 가능성",
}
_TIMEPOINT_NOTES = {
    "t1": "분기 3개월 중 1개월 수출만 반영된 초기 예상이라 오차가 큼 (참고: 같은 시점 증권가 평균 오차율 9.2%)",
    "t2": "분기 3개월 중 2개월 수출이 반영된 시점 (참고: 같은 시점 증권가 평균 오차율 7.8%)",
    "t3": "분기 3개월 수출이 모두 반영된 시점 (참고: 같은 시점 증권가 평균 오차율 5.3%)",
}


def render_consensus(result: dict | None) -> None:
    """알트 예상 범위와 증권가 예상 평균(컨센서스)을 비교해 판정, 그래프, 과거 검증 표를 보여 준다.

    계약:
        result: render_forecast()의 반환값. None이면 안내만 보여 준다.
        session_state와 위젯은 쓰지 않는다 (run_consensus는 부작용 없는 읽기라 Rerun마다 다시 계산해도 된다).
        FileNotFoundError, ValueError만 잡고 그 밖의 예외는 잡지 않는다. 실패해도 다른 구역은 계속 그려진다.
        판정과 지표는 예측 실행일 이전 최신 컨센서스로 정하고, 추이 그래프와 기록 표는
        backend.consensus_window 기간(다음 발표 분기 기간)만 보여 준다.
        반환값은 None이다.
    """
    if result is None:
        st.subheader("증권가 예상 평균과 비교")
        st.info("- 매출 예측 결과 없음 → 증권가 예상과 비교 불가")
        return
    view = _load_consensus_view(result)
    if view is None:
        return
    comparison, facts = view["comparison"], view["facts"]
    section_help = (
        f"- 출처: 금융정보업체 FnGuide 집계 증권가 예상 평균 (기준일: {facts['consensus_date']})\n"
        "- 비교 대상: 주가가 아닌 분기 매출\n"
        "- 추이 기간: 직전 분기 실적 발표일부터 이번 분기 발표 전날까지(다음 발표 분기·FQ1 기준)"
    )
    st.subheader("증권가 예상 평균과 비교", help=section_help)

    if comparison["status"] == "no_forecast":
        st.info("- 이 분기 매출 예상 없음 → 판정 불가")
        return
    if comparison["status"] == "no_consensus":
        st.info(f"- {_format_quarter_ko(facts['quarter'])} 증권가 예상 평균 자료 없음")
        _show_quarter_track(result)
        return

    date_short = facts["consensus_date"][5:].replace("-", "/") if len(facts["consensus_date"]) >= 10 else "-"
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("알트 예상 매출", facts["estimate"], help=f"- 예상 범위(과거 오차 기반): {facts['range']}")
    col2.metric(
        f"증권가 예상 평균 ({date_short} 기준)",
        facts["consensus"],
        help=f"- 뜻: 증권사들이 내놓은 이번 분기 매출 예상치의 평균(컨센서스)\n- 기준일: {facts['consensus_date']}\n- 출처: FnGuide 집계",
    )
    col3.metric(
        "알트와의 차이",
        facts["gap"],
        help="- 계산: (알트 예상 매출 ÷ 증권가 예상 평균 - 1) × 100\n- 참고용 수치이며 판정은 차이가 아니라 예상 범위로 결정",
    )
    col4.metric(
        "판정 결과",
        _format_verdict_ko(facts["verdict"]),
        help="- 증권가 예상 평균이 알트 예상 범위(하한\\~상한) 안이면 '예상 수준(부합)'\n"
        "- 범위 아래면 '예상보다 높음(상회)', 위면 '예상보다 낮음(하회)'",
    )

    lines = [f"- 판정 근거: {_VERDICT_NOTES.get(facts['verdict'], _format_verdict_ko(facts['verdict']))}"]
    if view["timepoint"] in _TIMEPOINT_NOTES:
        lines.append(f"- 반영 시점: {_TIMEPOINT_NOTES[view['timepoint']]}")
    if view["timepoint_note"]:
        lines.append(f"- 주의: {_simplify_timepoint_note(view['timepoint_note'])}")
    if comparison["wide_band"]:
        lines.append(
            f"- 주의: 예상 범위가 넓음 (상하한 차이가 예상 매출의 {_format_pct_text(facts['band_width'])}) → 판정은 참고용"
        )
    actual = view["actual"]
    if actual["status"] == "ok":
        lines.append(
            f"- 실적 발표됨: 실제 매출 {backend.trillion_text(actual['actual_krw'])}, 알트 오차 {facts['actual_error']}, "
            f"실제 매출은 알트 예상 {actual['position']} (결과 발표 뒤 다시 계산한 값)"
        )
    st.markdown("\n".join(lines))
    _show_consensus_band(view, result)
    window = _show_consensus_timeline(view, result)
    _show_quarter_track(result)
    records = backend.consensus_display_table(backend.consensus_window_history(view, result))
    with st.expander(_consensus_records_label(window)):
        st.dataframe(
            records,
            hide_index=True,
            column_config=_filter_column_config(
                records,
                {
                    "컨센서스(조 원)": st.column_config.TextColumn("증권가 예상 평균(조 원)"),
                },
            ),
        )


def _simplify_timepoint_note(note: str) -> str:
    """시점 불일치 안내에서 t1/t2/t3 내부 기호를 쉬운 표현으로 바꾼다."""
    return (
        note.replace("t1 시점", "수출 1개월 반영 시점")
        .replace("t2 시점", "수출 2개월 반영 시점")
        .replace("t3 시점", "수출 3개월 반영 시점")
    )


def _consensus_records_label(window: dict | None) -> str:
    """증권가 예상 기록 expander 제목을 만든다 (FQ1 표현 제거)."""
    start = window.get("start") if isinstance(window, dict) else None
    end = window.get("end") if isinstance(window, dict) else None
    if not start or not end:
        return "증권가 예상 일별 기록 (기간 정보 없음)"
    if start > end:
        return "증권가 예상 일별 기록 (아직 직전 분기 실적 발표 전)"
    return f"증권가 예상 일별 기록 ({start}\\~{end})"


def _load_consensus_view(result: dict, show_errors: bool = True) -> dict | None:
    """backend.run_consensus를 부르고, 파일이 없거나 잘못됐으면 (show_errors면 안내를 보여 주고) None을 돌려준다."""
    try:
        return backend.run_consensus(result["forecast"], result["as_of"], actuals=result.get("actuals"))
    except FileNotFoundError:
        if show_errors:
            st.warning("- 증권가 예상 평균 자료(data/consensus.csv) 없음")
        return None
    except ValueError as exc:
        if show_errors:
            st.error(f"**증권가 예상 평균 자료 읽기 실패**\n\n- 원인: {_md_plain(exc)}\n- 확인할 곳: data/consensus.csv", icon="🚫")
        return None


def _show_consensus_band(view: dict, result: dict) -> None:
    """알트 예상 범위 막대 위에 알트 예상 매출과 증권가 예상 평균을 점으로 그린다."""
    forecast, consensus = result["forecast"], view["consensus"]
    band = [{"from": forecast["lower_krw"] / 1e12, "to": forecast["upper_krw"] / 1e12, "row": "매출(조 원)"}]
    alt_label = "알트 예상 매출"
    consensus_label = f"증권가 예상 평균 ({consensus['consensus_date']})"
    points = [
        {"name": alt_label, "value": forecast["estimate_krw"] / 1e12, "row": "매출(조 원)"},
        {"name": consensus_label, "value": consensus["consensus_revenue_krw"] / 1e12, "row": "매출(조 원)"},
    ]
    bar = alt.Chart(alt.Data(values=band)).mark_bar(height=26, opacity=0.22, color=_COLOR_ALT).encode(
        x=alt.X("from:Q", title="매출 (조 원) · 음영 = 알트 예상 범위", scale=alt.Scale(zero=False)),
        x2="to:Q",
        y=alt.Y("row:N", title=None, axis=None),
    )
    dots = alt.Chart(alt.Data(values=points)).mark_point(size=180, filled=True).encode(
        x="value:Q",
        y=alt.Y("row:N", axis=None),
        color=alt.Color(
            "name:N",
            title=None,
            scale=alt.Scale(domain=[alt_label, consensus_label], range=[_COLOR_ALT, _COLOR_CONSENSUS]),
        ),
        shape=alt.Shape("name:N", title=None),
        tooltip=[alt.Tooltip("name:N", title="구분"), alt.Tooltip("value:Q", title="매출(조 원)", format=",.1f")],
    )
    st.altair_chart((bar + dots).properties(height=90), width="stretch")


_TIMELINE_KINDS = ["컨센서스", "알트 추정", "증권사"]
_TIMELINE_COLORS = [_COLOR_CONSENSUS, _COLOR_ALT, _COLOR_BROKER]  # 그래프에 있는 종류만 범례에 넣는다
_TIMELINE_LEGEND_EXPR = (
    "datum.label == '컨센서스' ? '증권가 예상 평균' : "
    "datum.label == '알트 추정' ? '알트 예상 매출' : '개별 증권사'"
)


def _shift_iso_date(iso_date: str, days: int) -> str:
    """'YYYY-MM-DD' 날짜를 days일 이동한 문자열을 돌려준다."""
    from datetime import date, timedelta  # 팀 규칙 3: 맨 위 import 줄을 고치지 않으려고 여기서 가져온다

    return (date.fromisoformat(iso_date) + timedelta(days=days)).isoformat()


def _alt_datetime(iso_date: str) -> alt.DateTime:
    """'YYYY-MM-DD' 문자열을 Vega-Lite DateTime 객체(UTC)로 바꾼다."""
    year, month, day = (int(part) for part in iso_date.split("-"))
    return alt.DateTime(year=year, month=month, date=day, utc=True)


def _timeline_display_bounds(timeline: object, window: dict) -> tuple[str, str, str, str]:
    """실제 데이터(증권가 예상·증권사 리포트)가 있는 기간으로 X축 범위를 계산해 빈 오른쪽 여백을 줄인다.

    Returns:
        (표시 시작일, 표시 마지막 데이터일, X축 시작일, X축 끝일).
    """
    data_dates = [
        str(when)
        for kind, when in zip(timeline["kind"], timeline["date"])
        if kind != "알트 추정" and when
    ]
    start = window.get("start") or (min(data_dates) if data_dates else None)
    last_data = max(data_dates) if data_dates else (window.get("last_data_date") or window.get("end"))
    if not start or not last_data:
        fallback = str(window.get("start") or window.get("end") or "")
        return fallback, fallback, fallback, fallback
    if last_data < start:
        start = min(data_dates) if data_dates else last_data
    x_start = _shift_iso_date(start, -1) if start == last_data else start
    x_end = _shift_iso_date(last_data, 1)
    return start, last_data, x_start, x_end


def _major_broker_labels(timeline: object) -> list[dict]:
    """추이 그래프의 증권사 점 중 최고·최저 매출 예상 2곳(1곳뿐이면 1곳)의 라벨 데이터를 뽑는다."""
    brokers = [
        {
            "name": str(name),
            "date": str(when),
            "revenue_trillion": float(revenue),
            "label": f"{name} ({float(revenue):.1f}조)",
        }
        for kind, name, when, revenue in zip(
            timeline["kind"], timeline["name"], timeline["date"], timeline["revenue_trillion"]
        )
        if kind == "증권사"
    ]
    if not brokers:
        return []
    highest = max(brokers, key=lambda item: item["revenue_trillion"])
    lowest = min(brokers, key=lambda item: item["revenue_trillion"])
    if highest is lowest or (highest["name"] == lowest["name"] and highest["date"] == lowest["date"]):
        return [highest]
    return [highest, lowest]


def _show_consensus_timeline(view: dict, result: dict) -> dict:
    """직전 분기 실적 발표 이후의 일별 증권가 예상 평균, 알트 예상 매출 가로선, 증권사 리포트 점을 한 그래프로 그린다.

    리포트 점은 F 구역과 같은 backend.run_reports 결과를 조용히 읽어 얹는다 (리포트 파일 오류는 F 구역이 알린다).

    Returns:
        backend.consensus_window 결과 (기록 표 제목에 기간을 쓰려고 돌려준다).
    """
    window = backend.consensus_window(view, result)
    reports_view = _load_reports_view(result, show_errors=False)
    timeline = backend.consensus_timeline_table(view, reports_view, result)
    if len(timeline) == 0:
        if window["notes"]:
            st.caption("\n".join(f"- {_simplify_window_note(note)}" for note in window["notes"]))
        return window

    quarter_ko = _format_quarter_ko(view["quarter"])
    display_start, display_end, x_start, x_end = _timeline_display_bounds(timeline, window)
    st.markdown(f"**{quarter_ko} 증권가 예상의 변화 ({display_start}\\~{display_end})**")

    has_brokers = bool((timeline["kind"] == "증권사").any())
    hover_only = True
    if has_brokers:
        hover_only = st.checkbox(
            "증권사 이름 마우스 올려서 확인 (기본)",
            value=True,
            key="consensus_hover_only",
            help="- 기본 상태: 겹침을 막기 위해 증권사 점에 마우스를 올리면 이름과 매출 예상 표시\n"
            "- 해제 시: 최고·최저 주요 증권사 2곳의 이름을 그래프에 함께 표시",
        )

    shown = [(kind, hue) for kind, hue in zip(_TIMELINE_KINDS, _TIMELINE_COLORS) if (timeline["kind"] == kind).any()]
    color = alt.Color(
        "kind:N",
        title=None,
        scale=alt.Scale(domain=[kind for kind, _ in shown], range=[hue for _, hue in shown]),
        legend=alt.Legend(labelExpr=_TIMELINE_LEGEND_EXPR),
    )
    x_scale = alt.Scale(domain=[_alt_datetime(x_start), _alt_datetime(x_end)]) if x_start and x_end else alt.Undefined
    x_enc = alt.X("date:T", title="기준일 / 발간일", axis=alt.Axis(format="%m/%d"), scale=x_scale)
    y_enc = alt.Y("revenue_trillion:Q", title="분기 매출 (조 원)", scale=alt.Scale(zero=False))

    base = alt.Chart(timeline).encode(
        x=x_enc,
        y=y_enc,
        color=color,
        tooltip=[
            alt.Tooltip("name:N", title="이름"),
            alt.Tooltip("date:T", title="날짜", format="%Y-%m-%d"),
            alt.Tooltip("revenue_trillion:Q", title="매출(조 원)", format=",.2f"),
        ],
    )
    layers = [
        base.transform_filter(alt.datum.kind == "컨센서스").mark_line(
            interpolate="step-after", strokeWidth=2.2, clip=True
        ),
        base.transform_filter(alt.datum.kind == "알트 추정").mark_line(
            strokeDash=[6, 4], strokeWidth=2.0, clip=True
        ),
        base.transform_filter(alt.datum.kind == "증권사").mark_circle(
            size=120, opacity=0.9, stroke="white", strokeWidth=1, clip=True
        ),
    ]
    if has_brokers and not hover_only:
        major_brokers = _major_broker_labels(timeline)
        if major_brokers:
            layers.append(
                alt.Chart(alt.Data(values=major_brokers))
                .mark_text(dx=9, align="left", fontSize=11, fontWeight="bold", clip=True)
                .encode(x=x_enc, y=y_enc, text="label:N", color=alt.value("#374151"))
            )

    st.altair_chart(alt.layer(*layers).properties(height=300), width="stretch")
    last_date = window["last_data_date"] or "-"
    lines = [f"- 증권가 예상 자료는 {last_date}까지 반영 (빈 오른쪽 구간 축소 표시)"]
    alt_name = "결과 발표 뒤 다시 계산한 값" if window["posthoc"] else f"{result['as_of']} 기준 예상 값"
    lines.append(f"- 알트 예상 매출: {alt_name}을 기간 전체 가로 점선으로 표시")
    if reports_view is not None and reports_view["summary"]["status"] == "ok":
        shown_count = int((timeline["kind"] == "증권사").sum())
        hidden = reports_view["summary"]["count"] - shown_count
        lines.append(
            f"- 개별 증권사 점: ② 증권사 리포트 종합의 최신 예상 {shown_count}건 (마우스 호버 시 상세 확인"
            + (f", 이전 발간 {hidden}건은 ② 표에서 확인" if hidden else "")
            + ")"
        )
    st.caption("\n".join(lines))
    return window

def _simplify_window_note(note: str) -> str:
    """consensus_window 안내 문구에서 내부 파일·작업 지시 표현을 순화한다."""
    return (
        note.replace("이 분기가 아직 FQ1이 아님", "아직 직전 분기 실적 발표 전이라 추이 집계 시작 전")
        .replace("(convert_fnguide.py로 다시 변환)", "(자료 반영 전)")
        .replace("(최신 엑셀로 다시 변환하면 늘어남)", "(이후 자료 반영 전)")
        .replace(backend.POSTHOC_NOTE, "결과 발표 뒤 다시 계산한")
    )


def _show_track_score_banner(summary: dict) -> None:
    """사후 검증 차트 상단에 과거 판정 적중률과 단순 기준('예상 수준' 고정) 대조 결과를 강조 표시한다."""
    scored = summary["scored"]
    eval_total = summary["eval_total"]
    alt_hits = summary["alt_hits"]
    baseline_hits = summary["baseline_hits"]
    period_ko = _format_quarter_range_ko(summary["quarters"] if scored > 0 else summary["eval_period"])

    if scored <= 0:
        st.info(
            f"**과거 판정 적중률: 집계 가능 분기 없음** ({_md_tilde(period_ko)} 기준 자료 부족)"
        )
        return

    hit_rate = alt_hits / scored * 100.0
    scope_note = (
        f"{_md_tilde(period_ko)} 기준"
        if scored == eval_total
        else f"평가 기간 {eval_total}개 분기 중 자료가 있는 {scored}개 분기({_md_tilde(period_ko)}) 기준"
    )
    headline = (
        f"**과거 판정 적중률: {alt_hits} / {scored}회 ({hit_rate:.1f}%) · "
        f"단순 기준('예상 수준' 고정) {baseline_hits}회**"
    )
    if alt_hits <= baseline_hits:
        gap_note = (
            "단순 기준과 동일"
            if alt_hits == baseline_hits
            else f"단순 기준보다 {baseline_hits - alt_hits}회 낮음"
        )
        st.warning(f"{headline} — {gap_note} ({scope_note}) → 단독 판단이 아닌 보조 참고용")
    else:
        st.info(
            f"{headline} — 단순 기준 대비 +{alt_hits - baseline_hits}회 우위 ({scope_note}, 참고용)"
        )


_TRACK_LEGEND_EXPR = (
    "datum.label == '컨센서스' ? '증권가 예상 평균' : "
    "datum.label == '알트 추정' ? '알트 예상 매출' : '실제 매출'"
)


def _show_quarter_track(result: dict) -> None:
    """과거 분기의 실제 매출, 알트 예상 매출(범위), 증권가 예상 평균과 현재 분기 예상을 그래프와 검증 표로 보여 준다.

    과거 분기(결과 발표 뒤 다시 계산한 값)는 채운 점과 선, 예측 대상 분기(실적 발표 전 현재 예상)는 속이 빈 마름모와
    점선 범위로 구분한다. 두 종류는 기준 시점이 달라 선으로 잇지 않는다.
    """
    track = backend.quarter_track_table(result)
    if len(track) == 0:
        return
    summary = backend.track_summary(track)
    st.markdown("**과거 분기별 예측 정확도 검증**")
    _show_track_score_banner(summary)

    all_quarters = list(dict.fromkeys(str(q) for q in track["quarter"]))
    period_choice = st.radio(
        "조회 구간",
        ["최근 8개 분기", "전체 기간"],
        index=0,
        horizontal=True,
        key="consensus_track_period",
        help="- 기본값은 최근 8개 분기 확대 표시 · 그래프를 드래그하거나 휠로 확대·이동 가능",
    )
    visible_quarters = all_quarters[-8:] if period_choice == "최근 8개 분기" else all_quarters

    long = backend.track_chart_long(track)
    labels = list(backend.TRACK_SERIES_LABELS.values())
    color = alt.Color(
        "series:N",
        title=None,
        scale=alt.Scale(domain=labels, range=[_COLOR_ACTUAL, _COLOR_ALT, _COLOR_CONSENSUS]),
        legend=alt.Legend(labelExpr=_TRACK_LEGEND_EXPR),
    )
    tooltip = [
        alt.Tooltip("quarter:O", title="분기"),
        alt.Tooltip("series:N", title="구분"),
        alt.Tooltip("stage:N", title="기준"),
        alt.Tooltip("trillion:Q", title="매출(조 원)", format=",.2f"),
    ]
    x = alt.X("quarter:O", title="분기")
    y = alt.Y("trillion:Q", title="매출 (조 원)", scale=alt.Scale(zero=False))
    filtered = alt.Chart(long).transform_filter(
        alt.FieldOneOfPredicate(field="quarter", oneOf=visible_quarters)
    )
    past = filtered.transform_filter(alt.datum.stage == backend.STAGE_T3)
    current = filtered.transform_filter(alt.datum.stage == backend.STAGE_CURRENT)
    actual_only = alt.datum.series == labels[0]
    alt_only = alt.datum.series == labels[1]
    cons_only = alt.datum.series == labels[2]

    layers = [
        past.transform_filter(alt_only).mark_rule(opacity=0.2, strokeWidth=7).encode(
            x=x, y="lower:Q", y2="upper:Q", color=color
        ),
        current.transform_filter(alt_only).mark_rule(opacity=0.35, strokeWidth=2.5, strokeDash=[4, 3]).encode(
            x=x, y="lower:Q", y2="upper:Q", color=color
        ),
        past.transform_filter(actual_only).mark_line(
            strokeWidth=2.6, point=alt.OverlayMarkDef(filled=True, size=55)
        ).encode(x=x, y=y, color=color, tooltip=tooltip),
        past.transform_filter(alt_only).mark_line(
            strokeWidth=2.2, strokeDash=[6, 4], point=alt.OverlayMarkDef(filled=True, size=50)
        ).encode(x=x, y=y, color=color, tooltip=tooltip),
        past.transform_filter(cons_only).mark_line(
            strokeWidth=1.8, point=alt.OverlayMarkDef(filled=True, shape="square", size=55)
        ).encode(x=x, y=y, color=color, tooltip=tooltip),
        current.mark_point(shape="diamond", filled=False, size=150, strokeWidth=2).encode(
            x=x, y=y, color=color, tooltip=tooltip
        ),
    ]
    st.altair_chart(alt.layer(*layers).properties(height=320).interactive(), width="stretch")

    track_table = backend.track_display_table(track)
    st.dataframe(
        track_table,
        hide_index=True,
        column_config=_filter_column_config(
            track_table,
            {
                "기준": st.column_config.TextColumn("기준 시점"),
                "실적": st.column_config.TextColumn("실제 매출(조 원)"),
                "알트(범위)": st.column_config.TextColumn("알트 예상(범위, 조 원)"),
                "컨센서스": st.column_config.TextColumn("증권가 예상(조 원)"),
                "실적 서프라이즈": st.column_config.TextColumn("깜짝 실적 여부"),
            },
        ),
    )
    st.caption(
        "- 선 구분: 실제 매출(짙은 실선) · 알트 예상 매출(파란 파선 + 음영 범위) · 증권가 예상 평균(주황 사각형 실선) · "
        "그래프 드래그·휠로 확대/이동 가능\n"
        "- 채운 점과 선: 지난 분기, 3개월 수출이 모두 나온 시점(분기 끝난 다음 달 16일) 기준으로 다시 계산한 값\n"
        "- 속이 빈 마름모와 점선 범위: 실적 발표 전 현재 분기의 예상 값 (기준 시점이 달라 선으로 잇지 않음)\n"
        "- 깜짝 실적 여부: 실제 매출이 증권가 예상 평균보다 5.3%(과거 증권가 예상 평균 오차율) 넘게 높으면 '상회', 낮으면 '하회'"
    )

def _md_tilde(text: str) -> str:
    """마크다운에서 "~"가 취소선으로 바뀌지 않게 이스케이프한다."""
    return str(text).replace("~", "\\~")


# =============================================================================
# F. 리포트 종합 (Must ③: 알트 팀이 정리해 올린 data/reports.csv)
# =============================================================================
def _clean_report_highlight(item: str, summary: dict, result: dict) -> str:
    """backend.reports_highlights 문장의 내부 용어와 '%p' 오용을 쉬운 표현으로 순화한다."""
    text = (
        item.replace("%p", "%")
        .replace("증권사 간 추정 차이(최고-최저) 평균 대비 ", "증권사 예상치 차이(최고-최저): 평균의 ")
        .replace("발간일 컨센서스 대비:", "발간일 증권가 예상 평균 대비:")
        .replace("컨센서스보다", "증권가 예상 평균보다")
        .replace("컨센서스와 같은 수준", "증권가 예상 평균과 같은 수준")
        .replace("리포트 평균 vs 컨센서스", "리포트 평균 vs 증권가 예상 평균")
        .replace("컨센서스 기준일이 최신 리포트보다 이전 → 컨센서스 자료 갱신 확인 필요", "증권가 예상 평균 기준일이 최신 리포트보다 이전")
        .replace("알트 추정 ", "알트 예상 매출 ")
        .replace("숫자 점검 필요 ", "다른 증권사와 차이가 큰 예상 ")
        .replace("(표의 '점검' 열, 원문에서 단위와 분기 확인)", "(표의 '유의 사항' 열 참고)")
        .replace("원문 대조 전 리포트 ", "추가 확인 예정 리포트 ")
        .replace("(checked_by 확인필요)", "(원문 최종 확인 진행 중)")
    )
    if text.endswith("리포트 범위 밖") and result.get("status") == "ok":
        estimate = result["forecast"].get("estimate_krw")
        min_krw = summary.get("min_krw")
        max_krw = summary.get("max_krw")
        if isinstance(estimate, (int, float)) and isinstance(min_krw, (int, float)) and estimate < min_krw:
            text = text.removesuffix("리포트 범위 밖") + f"가장 낮은 리포트({backend.trillion_text(min_krw)})보다 낮음"
        elif isinstance(estimate, (int, float)) and isinstance(max_krw, (int, float)) and estimate > max_krw:
            text = text.removesuffix("리포트 범위 밖") + f"가장 높은 리포트({backend.trillion_text(max_krw)})보다 높음"
    return text


def render_reports(result: dict | None) -> None:
    """증권사 리포트 예상을 증권사별 최신 1건으로 모아 요약 지표, 핵심 정리, 비교 차트, 표로 보여 준다.

    계약:
        result: render_forecast()의 반환값. None이면 안내만 보여 준다.
        자료는 알트 팀이 리포트를 내려받아 AI로 정리하고 원문과 대조해 올린 data/reports.csv뿐이다
        (앱은 리포트를 수집하거나 LLM을 부르지 않는다). 분기는 사이드바의 대상 분기를 그대로 쓴다.
        실적이 발표된 분기는 발표 전날까지 발간된 리포트만 집계한다 (backend.run_reports).
        매출 예상 외에 '필요한 수출액(억 달러)'도 함께 보여 준다: 알트가 쓴 '분기 수출 1달러당 매출'로
        각 예상(증권사, 증권가 예상 평균)을 그 매출에 필요한 생산 거점 분기 수출로 바꾼 값이다.
        session_state는 쓰지 않는다. 위젯 key는 reports_로 시작한다.
        key_point는 st.dataframe으로만 보여 준다 (마크다운으로 해석하지 않음).
    """
    st.subheader(
        "증권사 리포트 종합",
        help="- 알트 팀이 증권사 리포트 원문을 AI로 요약하고 원문과 대조해 정리한 자료\n"
        "- 한 증권사로 통계가 쏠리지 않도록 증권사별 최신 1건만 집계",
    )
    if result is None:
        st.info("- 매출 예측 결과 없음 → 리포트 비교 불가")
        return
    view = _load_reports_view(result, show_errors=True)
    if view is None:
        return
    facts, summary, export = view["facts"], view["summary"], view["export"]
    scope = _reports_scope_note(view)
    if summary["status"] != "ok":
        st.info(f"- {_format_quarter_ko(facts['quarter'])} 리포트 자료 미등록\n- {scope}")
        return
    consensus_view = _load_consensus_view(result, show_errors=False)
    alt_estimate = result["facts"]["estimate"] if result["status"] == "ok" else "-"

    st.markdown("**매출 기준**")
    col1, col2, col3, col4 = st.columns([0.8, 1, 1.6, 1])
    col1.metric("리포트", facts["count"], help=f"- 증권사별 최신 1건만 집계\n- 최신 발간일: {facts['latest_date']}")
    col2.metric("리포트 평균 예상", facts["mean"])
    col3.metric("최저~최고", facts["range"])
    col4.metric("알트 예상 매출", alt_estimate)

    if export["available"]:
        consensus_export = "-"
        if consensus_view is not None and consensus_view["consensus"]["status"] == "ok":
            consensus_export = backend.export_text(
                consensus_view["consensus"]["consensus_revenue_krw"] / export["krw_per_export_usd"]
            )
        st.markdown("**수출 기준 (생산 거점 분기 수출로 환산)**")
        col1, col2, col3, col4 = st.columns(4)
        col1.metric(
            "알트 분기 수출 예상",
            backend.export_text(export["alt_quarter_export_usd"]),
            help=f"- 반영 {export['months_available']}개월 수출 × 3 ÷ 반영 개월",
        )
        col2.metric(
            "증권가 예상에 필요한 수출",
            consensus_export,
            help="- 증권가 예상 평균 매출이 나오려면 필요한 이천·청주 분기 수출 규모\n- 계산: 증권가 예상 평균 ÷ 수출 1달러당 매출",
        )
        col3.metric(
            "리포트 평균에 필요한 수출",
            backend.export_text(export["mean_export_usd"]),
            help="- 리포트 평균 예상 매출이 나오려면 필요한 이천·청주 분기 수출 규모",
        )
        col4.metric(
            "수출 1달러당 매출",
            f"{export['krw_per_export_usd']:,.0f}원",
            help="- 계산: 알트 예상 매출 ÷ 알트 분기 수출 예상 (= 수출 대비 매출 배수 × 분기 평균 환율)",
        )
        st.caption("- 각 매출 예상이 나오려면 이천·청주에서 이번 분기 수출이 얼마나 필요한지 환산한 참고값")

    highlights = backend.reports_highlights(view, consensus_view, result)
    if highlights:
        cleaned_highlights = [_clean_report_highlight(item, summary, result) for item in highlights]
        with st.container(border=True):
            st.markdown("**핵심 정리**")
            st.markdown("\n".join(f"- {_md_tilde(item)}" for item in cleaned_highlights))

    _show_reports_chart(backend.revenue_comparison_table(view, consensus_view, result))
    checks = backend.reports_checks(view, consensus_view, result)
    table = backend.reports_display_table(
        view["table"],
        export["krw_per_export_usd"],
        consensus_view["history"] if consensus_view is not None else None,
        checks,
    )
    st.dataframe(
        table,
        hide_index=True,
        column_config=_filter_column_config(
            table,
            {
                "매출 추정(조 원)": st.column_config.TextColumn("매출 예상(조 원)"),
                "발간일 컨센서스(조 원)": st.column_config.TextColumn("발간일 증권가 예상(조 원)"),
                "컨센 대비": st.column_config.TextColumn("증권가 예상 대비"),
                "수출 환산(억 달러)": st.column_config.TextColumn("필요한 수출(억 달러)"),
                "점검": st.column_config.TextColumn("유의 사항"),
                "원문": st.column_config.LinkColumn("원문", display_text=r"https?://(?:www\.)?([^/]+)"),
            },
        ),
    )
    lines = [
        f"- {scope}",
        "- 핵심 포인트: 알트 팀이 리포트 원문을 AI로 요약한 한 줄 (원문은 링크로 연결, 투자의견·목표주가 미표시)",
    ]
    if "확인" in table.columns:
        lines.append("- 확인 전: 알트 팀이 원문과 최종 대조 중인 리포트 포함")
    if "점검" in table.columns:
        lines.append("- 유의 사항: 다른 자료와 차이가 커서 참고 시 유의가 필요한 예상치 (평균 집계에는 포함)")
    st.caption("\n".join(lines))


def _load_reports_view(result: dict, show_errors: bool) -> dict | None:
    """backend.run_reports를 부르고, 파일이 없거나 잘못됐으면 (show_errors면 안내를 보여 주고) None을 돌려준다."""
    try:
        return backend.run_reports(result["target_quarter"], result["as_of"], forecast_result=result)
    except FileNotFoundError:
        if show_errors:
            st.warning("- 리포트 자료(data/reports.csv) 없음")
        return None
    except ValueError as exc:
        if show_errors:
            st.error(
                f"**리포트 자료 읽기 실패**\n\n- 원인: {_md_plain(exc)}\n- 확인할 곳: data/reports.csv",
                icon="🚫",
            )
        return None


def _reports_scope_note(view: dict) -> str:
    """리포트 집계 범위 한 줄 (실적 발표된 분기는 발표 전날까지)."""
    if view["announced_date"]:
        note = f"집계 범위: 실적 발표({view['announced_date']}) 전날 {view['cutoff']}까지 발간된 리포트"
        if view["excluded_after_announcement"]:
            note += f" (발표 뒤 발간 {view['excluded_after_announcement']}건 제외)"
        return note
    return f"집계 범위: {view['cutoff']}까지 발간된 리포트"


_REPORTS_LEGEND_EXPR = (
    "datum.label == '증권사' ? '개별 증권사' : "
    "datum.label == '컨센서스' ? '증권가 예상 평균' : '알트 예상 매출'"
)


def _show_reports_chart(table: object) -> None:
    """증권사 예상, 증권가 예상 평균, 알트 예상 매출을 매출 축 위의 점으로 그린다 (툴팁에 필요한 수출액)."""
    if len(table) == 0:
        return
    chart = (
        alt.Chart(table)
        .mark_circle(size=220, stroke="white", strokeWidth=1)
        .encode(
            x=alt.X("revenue_trillion:Q", title="분기 매출 예상 (조 원)", scale=alt.Scale(zero=False)),
            y=alt.Y("name:N", title=None, sort=alt.EncodingSortField(field="revenue_trillion", order="descending")),
            color=alt.Color(
                "kind:N",
                title="구분",
                scale=alt.Scale(
                    domain=["증권사", "컨센서스", "알트 추정"],
                    range=[_COLOR_BROKER, _COLOR_CONSENSUS, _COLOR_ALT],
                ),
                legend=alt.Legend(labelExpr=_REPORTS_LEGEND_EXPR),
            ),
            tooltip=[
                alt.Tooltip("name:N", title="이름"),
                alt.Tooltip("date:N", title="기준일"),
                alt.Tooltip("revenue_trillion:Q", title="매출 예상(조 원)", format=",.1f"),
                alt.Tooltip("export_100m_usd:Q", title="필요한 수출(억 달러)", format=",.1f"),
            ],
        )
        .properties(height=36 * len(table) + 40)
    )
    st.altair_chart(chart, width="stretch")

# =============================================================================
# C. 수출 현황 (담당: 신해성)
# =============================================================================
_EXPORTS_MONTHS_MIN = 6
_EXPORTS_MONTHS_MAX = 36


def _is_valid_exports_months(value: object) -> bool:
    """차트 기간 슬라이더 값이 허용 범위(6~36개월 정수) 안인지 확인한다."""
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and _EXPORTS_MONTHS_MIN <= value <= _EXPORTS_MONTHS_MAX
    )


def _sync_exports_months() -> None:
    """차트 기간 슬라이더 변경 시 위젯과 분리된 백업 키에 값을 저장해 오류 중단 뒤에도 유지한다."""
    current = st.session_state.get("exports_months")
    if _is_valid_exports_months(current):
        st.session_state["exports_months_saved"] = current


def _sync_exports_regions() -> None:
    """선택한 지역 목록을 위젯과 분리된 백업 키에 저장해 오류 중단 뒤에도 유지한다."""
    current = st.session_state.get("exports_regions")
    if isinstance(current, list):
        st.session_state["exports_regions_saved"] = list(current)


def render_exports(upload: dict) -> None:
    """업로드 반영 지표와 월별 수출 추이를 표시한다.

    계약:
        upload: load_upload()의 반환값.
        차트 자료는 imported["exports"]의 전체 병합 표를 사용한다.
        반환값은 None이다.

    데이터 가공과 단위 변환은 backend에 위임한다.
    기간과 지역 필터는 이 탭 본문 상단에 배치해 사이드바를 단순하게 유지한다.
    오류 CSV 업로드로 st.stop()이 실행돼 위젯 키가 정리돼도 별도 백업 키(exports_months_saved,
    exports_regions_saved)에서 직전 선택 값을 복원해 슬라이더가 최솟값(6)으로 초기화되지 않게 한다.
    """
    imported = upload["imported"]

    st.subheader("생산 거점 수출 현황 (이천시 · 청주시)")
    st.caption("메모리 반도체 · 자료 반영 결과와 월별 수출 추이")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("올린 행", f"{imported['raw_rows']:,}행", help="- 불러온 CSV 전체 행 수")
    col2.metric("분석에 쓴 행", f"{imported['clean_rows']:,}행", help="- 이천·청주 메모리 반도체 행만 골라 분석에 사용한 수")
    col3.metric("새로 추가된 행", f"{imported['added']:,}행", help="- 기존 저장 자료에 없던 월·지역 행 수")
    col4.metric("기존 행 갱신", f"{imported['updated']:,}행", help="- 기존 저장 자료에 이미 있어 새 값으로 바꾼 행 수")

    st.caption("- 같은 월·지역 자료는 새 값으로 갱신, 없던 달은 추가 (아래 차트 필터는 그래프에만 적용)")

    # 다른 구역의 상태는 변경하지 않는다. 위젯 키가 오류 중단으로 지워졌으면 백업 키에서 복원한다.
    saved_months = st.session_state.get("exports_months_saved")
    if not _is_valid_exports_months(saved_months):
        saved_months = backend.CHART_MONTHS
        st.session_state["exports_months_saved"] = saved_months

    if not _is_valid_exports_months(st.session_state.get("exports_months")):
        st.session_state["exports_months"] = saved_months

    filter_col1, filter_col2 = st.columns([1.2, 1])
    with filter_col1:
        months = st.slider(
            "차트 기간 (최근 몇 개월)",
            min_value=_EXPORTS_MONTHS_MIN,
            max_value=_EXPORTS_MONTHS_MAX,
            key="exports_months",
            on_change=_sync_exports_months,
            help="- 자료가 있는 마지막 N개월 표시\n- 누락된 달은 임의로 채우지 않음",
        )
    st.session_state["exports_months_saved"] = months

    table = backend.exports_chart_table(imported["exports"], last_months=months)

    if len(table) == 0:
        st.info("- 차트로 표시할 이천시·청주시 수출 자료 없음")
        return

    options = list(table.columns)

    if "exports_regions_saved" not in st.session_state:
        st.session_state["exports_regions_saved"] = list(options)

    if "exports_regions" not in st.session_state:
        saved_regions = st.session_state["exports_regions_saved"]
        restored = [region for region in saved_regions if region in options]
        st.session_state["exports_regions"] = restored if (restored or saved_regions == []) else list(options)
    else:
        # 데이터가 아니라 위젯의 선택 상태만 정리한다.
        st.session_state["exports_regions"] = [
            region for region in st.session_state["exports_regions"] if region in options
        ]

    with filter_col2:
        regions = st.multiselect(
            "차트에 표시할 지역",
            options=options,
            key="exports_regions",
            on_change=_sync_exports_regions,
        )
    st.session_state["exports_regions_saved"] = list(regions)

    if not regions:
        st.info("- 위 필터에서 지역을 1개 이상 선택 필요")
        return

    st.caption(
        f"표시 구간 {table.index[0]} ~ {table.index[-1]} · 최근 {len(table)}개월 · "
        "단위: 억 달러 · 출처: 관세청 시군구별 수출"
    )

    chart = (
        alt.Chart(backend.exports_chart_long(imported["exports"], last_months=months))
        .transform_filter(alt.FieldOneOfPredicate(field="region", oneOf=regions))
        .mark_line(point=True, strokeWidth=2.2)
        .encode(
            x=alt.X("ym:O", title="월"),
            y=alt.Y("export_100m_usd:Q", title="수출 (억 달러)", axis=alt.Axis(format=",.1f")),
            color=alt.Color(
                "region:N",
                title="지역",
                scale=alt.Scale(range=[_COLOR_ALT, _COLOR_CONSENSUS, _COLOR_ACTUAL, _COLOR_BROKER]),
            ),
            tooltip=[
                alt.Tooltip("ym:O", title="월"),
                alt.Tooltip("region:N", title="지역"),
                alt.Tooltip("export_100m_usd:Q", title="수출 (억 달러)", format=",.2f"),
            ],
        )
        .properties(height=380)
    )
    st.altair_chart(chart, width="stretch")

# =============================================================================
# D. 상세 데이터 표 (담당: 이다현)
# =============================================================================
def render_details(upload: dict, result: dict | None) -> None:
    """분석에 쓴 수출 자료, 분기 집계, 예측 기록, 원본 CSV 표를 보여 준다.

    계약:
        upload: load_upload()의 반환값
        result: render_forecast()의 반환값. None이면 예측에 딸린 부분(분기 집계, 예측 기록)은 건너뛴다
        (AI 요약 브리프는 상단 고정 요약 카드에서 표시한다)
    """
    st.subheader("상세 데이터 표")
    if result is None:
        st.info("- 매출 예측 결과 없음 → 분기별 집계와 예측 기록은 표시 불가")

    tab_clean, tab_quarter, tab_history, tab_raw = st.tabs(["분석에 쓴 수출 자료", "분기별 집계", "예측 기록", "올린 원본 CSV"])

    with tab_clean:
        st.caption("- 이천시·청주시 메모리 반도체 월별 수출 (저장 자료 + 이번 불러온 자료 전체)")
        exports_table = backend.exports_display_table(upload["imported"]["exports"])
        st.dataframe(exports_table, hide_index=True)

    with tab_quarter:
        if result is None:
            st.info("- 매출 예측 결과 없음 → 분기별 집계 표시 불가")
        else:
            st.caption("- 두 지역 수출이 모두 있는 달만 더한 분기 합계와 분기 평균 환율")
            quarterly_table = backend.quarterly_display_table(result["quarterly"])
            st.dataframe(
                quarterly_table,
                hide_index=True,
                column_config=_filter_column_config(
                    quarterly_table,
                    {"반영 개월": st.column_config.NumberColumn("반영된 수출 개월")},
                ),
            )

    with tab_history:
        if result is None:
            st.info("- 매출 예측 결과 없음 → 예측 기록 표시 불가")
        else:
            st.caption(
                f"- {_format_quarter_ko(result['target_quarter'])} 예측 실행 기록 · 같은 날 다시 실행하면 그날 값으로 갱신"
            )
            history_table = backend.history_display_table(result["history"])
            st.dataframe(
                history_table,
                hide_index=True,
                column_config=_filter_column_config(
                    history_table,
                    {
                        "예상 매출(조 원)": st.column_config.TextColumn("알트 예상 매출(조 원)"),
                        "직전 분기 대비": st.column_config.TextColumn("지난 분기 대비"),
                        "적용 비율": st.column_config.TextColumn("수출 대비 매출 배수"),
                    },
                ),
            )

    with tab_raw:
        st.caption("- 불러온 CSV 원본 그대로 (다른 지역·품목 행 포함)")
        st.dataframe(upload["raw"], column_config=_raw_column_labels(upload["raw"]), hide_index=True)


def _show_llm_status(llm: dict | None) -> None:
    """브리프 아래에 LLM 호출 결과를 보여 준다 (13주차 실패 방어).

    - 실패하면 원인별 안내 문장을 보여 준다. 예외 원문이나 Traceback은 보여 주지 않는다.
    - 다시 시도해 볼 만한 실패(요청 몰림, 시간 초과, 네트워크 끊김, 형식 오류)면 '다시 받기' 버튼을 보여 준다.
      누르면 B 구역의 예측 캐시(forecast_cache_key)를 비워 run_forecast가 LLM을 다시 부르게 한다.
    - 실제 호출에 성공하면 모델명과 토큰 사용량을 보여 준다 (시연 증거, 토큰 리포트용).
    """
    if not llm:
        return
    if llm["llm_message"]:
        st.warning(f"- {llm['llm_message']}\n- 상태: {llm['llm_status']}")
        if llm["retryable"] and st.button("AI 브리프 다시 받기", key="details_llm_retry"):
            st.session_state.forecast_cache_key = None
            st.rerun()
    elif llm["usage"]:
        usage = llm["usage"]
        st.caption(
            f"실제 Claude 응답 · 모델 {usage['model']} · 입력 {usage['input_tokens']:,} 토큰 · "
            f"출력 {usage['output_tokens']:,} 토큰"
        )


_RAW_LABELS = {
    "priodTitle": "기간",
    "sggNm": "시군구",
    "hsSgn": "HS 코드",
    "korePrlstNm": "품목명",
    "expCnt": "수출 건수",
    "expUsdAmt": "수출금액(천 달러)",
    "impCnt": "수입 건수",
    "impUsdAmt": "수입금액(천 달러)",
    "cmtrBlncAmt": "무역수지(천 달러)",
    "collected_at": "수집일",
}


def _raw_column_labels(raw: object) -> dict[str, str]:
    """원본 표의 열 중 알고 있는 관세청 열에만 '표시 이름 (원래 이름)'을 붙인다."""
    return {column: f"{label} ({column})" for column, label in _RAW_LABELS.items() if column in raw.columns}


# =============================================================================
# 실행 순서 (담당: 강민규). 상단 고정 요약(A → B) 뒤 4개 탭(E, F, C, D)으로 나눠 보여 준다.
# 예상하지 못한 예외(코드 실수)는 여기 한 곳에서만 잡는다 (보안 체크리스트 7-a). 화면에는 일반 안내만 보이고
# Traceback은 로그(로컬 터미널, Cloud 로그)에만 남긴다. Community Cloud는 showErrorDetails를 고정해 설정으로는 숨길 수 없다.
# st.stop(), st.rerun()은 Exception이 아닌 BaseException을 상속하므로 이 처리에 걸리지 않는다.
# 각 구역의 예상한 오류(ValueError, FileNotFoundError)는 지금처럼 구역 안에서 원인과 고치는 방법을 보여 준다.
# =============================================================================
try:
    upload = load_upload()
    result = render_forecast(upload)
    _render_sidebar_glossary()
    tab_consensus, tab_reports, tab_exports, tab_details = st.tabs(
        ["① 시장 기대 비교", "② 증권사 리포트 종합", "③ 생산 거점 수출 현황", "④ 상세 데이터 표"]
    )
    with tab_consensus:
        render_consensus(result)
    with tab_reports:
        render_reports(result)
    with tab_exports:
        render_exports(upload)
    with tab_details:
        render_details(upload, result)
except Exception:  # 이 한 곳만 허용 (test_app_screens.py AP04)
    import logging  # 팀 규칙 3: 맨 위 import 줄을 고치지 않으려고 여기서 가져온다

    logging.getLogger("alt.app").exception("화면을 그리는 중 예상하지 못한 오류")
    st.error(
        "**예상하지 못한 오류로 화면 표시 중단**\n\n"
        "- 페이지 새로고침 후 다시 시도 필요\n"
        "- 계속되면 관리자에게 알림 (자세한 원인은 서버 로그에만 기록)",
        icon="🚫",
    )
