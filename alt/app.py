"""알트(ALT) 대시보드: Streamlit 화면.

실행: 폴더 안에서 streamlit run app.py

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
st.caption("첫 사례: SK하이닉스 · 생산 거점 수출 통계로 분기 매출을 먼저 추정하고 컨센서스, 증권사 리포트와 한 화면에서 비교")
st.caption(backend.DISCLAIMER)

with st.sidebar:
    st.markdown("**분석 기업**")
    st.markdown(
        "- SK하이닉스 (첫 사례)\n"
        "- 생산 거점: 이천시, 청주시\n"
        "- 수출 품목: 메모리 반도체(HS 854232)"
    )
    st.caption("기업 추가 = 생산 거점 시군구 + HS 코드 + 확정 매출 3가지 등록 (현재 구현, 검증은 SK하이닉스 1곳)")
    st.divider()
    st.markdown("**자료 출처 (앱은 읽기만 함)**")
    st.caption(
        "- 매출 컨센서스: FnGuide 분기 컨센서스를 변환한 data/consensus.csv\n"
        "- 증권사 리포트: 조원이 리포트를 내려받아 AI로 정리하고 원문과 대조한 data/reports.csv"
    )
    st.divider()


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
            "- 대상: 생산 거점(이천시, 청주시) 메모리 반도체(HS 854232) 월별 수출 CSV\n"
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
          사이드바 필터를 움직이면 스크립트 전체가 다시 실행되는데, 그때마다 같은 CSV를 다시 정제하고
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
        _show_upload_error(*pending_error)
        st.stop()

    # 4) 데이터 로드 전 첫 화면: 예시 데이터 버튼 + CSV 업로더 + 접이식 형식 안내
    if st.session_state.upload_result is None:
        with st.container(border=True):
            st.subheader("분석 시작하기")
            st.markdown(
                "- 별도 파일 준비 없이 **예시 데이터**로 바로 분석 결과를 확인하거나, 직접 준비한 수출 CSV를 업로드\n"
                "- 대상: 생산 거점(이천시, 청주시) 메모리 반도체(HS 854232) 월별 수출 자료"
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
            _show_upload_error(*pending_error)
            st.stop()

        if st.session_state.upload_result is None:
            if uploaded is None:
                st.stop()
            # 테스트 환경 등에서 st.file_uploader가 반환값만 직접 돌려준 경우 처리
            upload_key = (uploaded.name, uploaded.size)
            try:
                _import_source(uploaded, upload_key, uploaded.name, is_sample=False)
            except ValueError as exc:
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
            "- 원인: 이천시, 청주시 메모리 반도체(HS 854232) 행 없음\n" + stored_note
        )
    else:
        source_label = (
            f"예시 데이터 ({_md_plain(display_name)})"
            if st.session_state.upload_is_sample
            else _md_plain(display_name)
        )
        st.caption(
            f"현재 자료: {source_label} · {imported['raw_rows']:,}행 중 {imported['clean_rows']:,}행 반영 "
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
# B. 매출 예측 (담당: 신동훈)
# =============================================================================
def render_forecast(upload: dict) -> dict | None:
    """대상 분기를 고르게 하고 예측을 실행해 핵심 지표를 보여 준다.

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
    st.subheader("① 매출 예측")
    if "forecast_cache_key" not in st.session_state:  # 초기화 관용구: 세션에서 처음 한 번만 만든다
        st.session_state.forecast_cache_key = None
        st.session_state.forecast_result = None

    quarter = _select_forecast_quarter()
    refresh = st.sidebar.button(
        "최신 자료로 다시 예측",
        key="forecast_refresh",
        help="- data 폴더의 확정 매출(actuals.csv)·환율(fx.csv) 변경 시 사용\n"
        "- 같은 분기는 보관한 결과를 재사용하므로 새로 계산하려면 클릭",
    )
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
        st.warning(f"**{quarter} 매출 추정 불가**\n\n- {result['brief']}")
        if result["status"] == "no_data":
            st.caption("- 수출 CSV를 올렸는데도 이 안내가 보이면 환율 자료(data/fx.csv) 확인 (예측 = 수출 + 환율 필요)")
        return result

    _show_forecast_metrics(result["facts"])
    return result


def _select_forecast_quarter() -> str:
    """사이드바에서 대상 분기를 고르게 하고 고른 분기("YYYYQn")를 돌려준다."""
    quarters = backend.list_target_quarters()
    default = backend.default_target_quarter()
    index = quarters.index(default) if default in quarters else 0
    return st.sidebar.selectbox(
        "대상 분기 (매출을 추정할 분기)",
        quarters,
        index=index,
        key="forecast_quarter",
        help="- 선택 가능: 수출 자료가 있는 분기 + 진행 중인 분기\n"
        "- 기본값: 이천시·청주시 수출이 모두 집계된 가장 최근 달의 분기",
    )


def _show_forecast_metrics(facts: dict) -> None:
    """facts의 표시용 문자열로 핵심 지표 4개와 판정 한 줄을 보여 준다."""
    col1, col2, col3, col4 = st.columns([1, 1.6, 0.9, 0.9])  # 범위 문자열이 잘리지 않게 넓힌다
    col1.metric(
        f"{facts['quarter']} 예상 매출",
        facts["estimate"],
        help="- 계산: 분기 수출 추정 × 적용 비율 × 분기 평균 환율\n"
        "- 적용 비율: 과거 4개 분기 '매출 ÷ 원화 환산 수출' 비율에 평균·직전 분기·추세 연장 3가지 규칙 적용\n"
        "- 규칙 선택: 대상 분기 전 발표된 분기에서 오차가 가장 작았던 규칙 자동 선택(auto)",
    )
    col2.metric(
        "예상 범위",
        facts["range"],
        help="- 같은 방식으로 과거 분기를 추정했을 때 오차의 60%가 들어온 폭을 중앙값 양쪽에 적용\n"
        "- 반영된 수출 개월이 적을수록 넓어짐",
    )
    col3.metric("직전 분기 대비", facts["qoq"], help="- 직전 분기 확정 매출 대비 예상 매출 변화율")
    col4.metric(
        "반영된 수출 개월",
        facts["months"],
        help="- 이번 분기 3개월 중 수출 자료가 공표된 개월 수\n"
        "- 미공표 달: 지금까지의 월평균으로 3개월치 추정 (예: 10\\~11월 합계 80억 달러 → 80 ÷ 2 × 3 = 120억 달러)\n"
        "- 반영된 달이 적을수록 불확실성 증가",
    )
    st.markdown(f"- 최근 월 수출 이상치 판정: **{facts['anomaly']}**\n- 직전 분기 가이던스와 방향 비교: **{facts['consistency']}**")


def _show_forecast_error(quarter: str, exc: Exception) -> None:
    """run_forecast가 낸 오류의 원인과 확인할 곳을 보여 준다."""
    if isinstance(exc, FileNotFoundError):  # 원문에는 PC의 전체 경로와 영어 문장이 들어 있어 그대로 보여 주지 않는다
        st.error(f"**{quarter} 매출 예측 실패**\n\n- 원인: 확정 분기 매출 파일(data/actuals.csv) 없음", icon="🚫")
        st.markdown("- 확인할 곳: 저장소 `data` 폴더 안 `actuals.csv` 존재·파일 이름")
    else:  # backend의 ValueError 문장은 '필수 열 누락: ...'처럼 한국어 한 줄이다. 파일 값이 섞일 수 있어 서식 없이 보여 준다
        st.error(f"**{quarter} 매출 예측 실패**\n\n- 원인: {_md_plain(exc)}", icon="🚫")
        st.markdown("- 확인할 곳: `data/actuals.csv` 형식, `data/transcripts/` 컨콜 파일 인코딩")
    st.markdown("- 파일 수정 후 사이드바 '최신 자료로 다시 예측' 클릭")


# =============================================================================
# E. 컨센서스 비교 (Must ②: FnGuide 분기 컨센서스)
# =============================================================================
_VERDICT_NOTES = {
    "상회 전망": "컨센서스 < 알트 예상 범위 하한 → 실제 매출이 컨센서스를 웃돌 가능성",
    "부합": "컨센서스가 알트 예상 범위 안 → 컨센서스 수준 실적 가능성",
    "하회 전망": "컨센서스 > 알트 예상 범위 상한 → 실제 매출이 컨센서스에 못 미칠 가능성",
}
_TIMEPOINT_NOTES = {
    "t1": "t1(수출 1개월 반영): 검증 기준상 가장 이른 시점, 오차가 가장 큼 (참고: 같은 시점 컨센서스 MAPE 9.2%)",
    "t2": "t2(수출 2개월 반영): 참고로 같은 시점 컨센서스 MAPE 7.8%",
    "t3": "t3(수출 3개월 반영): 참고로 같은 시점 컨센서스 MAPE 5.3%",
}


def render_consensus(result: dict | None) -> None:
    """알트 예상 범위와 FnGuide 분기 매출 컨센서스를 비교해 판정, 그래프, 사후 검증 표를 보여 준다.

    계약:
        result: render_forecast()의 반환값. None이면 안내만 보여 준다.
        session_state와 위젯은 쓰지 않는다 (run_consensus는 부작용 없는 읽기라 Rerun마다 다시 계산해도 된다).
        FileNotFoundError, ValueError만 잡고 그 밖의 예외는 잡지 않는다. 실패해도 다른 구역은 계속 그려진다.
        판정과 지표는 예측 실행일 이전 최신 컨센서스로 정하고, 추이 그래프와 기록 표는
        backend.consensus_window 기간(이 분기가 FQ1이었던 기간)만 보여 준다.
        반환값은 None이다.
    """
    st.subheader("② 컨센서스 비교")
    if result is None:
        st.info("- 매출 예측 결과 없음 → 컨센서스 비교 불가")
        return
    view = _load_consensus_view(result)
    if view is None:
        return
    comparison, facts = view["comparison"], view["facts"]
    if comparison["status"] == "no_forecast":
        st.info("- 이 분기 매출 추정 없음 → 판정 불가")
        return
    if comparison["status"] == "no_consensus":
        st.info(f"- {facts['quarter']} 컨센서스 없음 (data/consensus.csv 범위 밖, convert_fnguide.py로 다시 변환)")
        _show_quarter_track(result)
        return

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("알트 추정", facts["estimate"], help=f"- 예상 범위(과거 오차 기반): {facts['range']}")
    col2.metric(
        f"매출 컨센서스 ({facts['consensus_date'][5:].replace('-', '/')})",
        facts["consensus"],
        help=f"- 기준일: {facts['consensus_date']} (예측 실행일 이전 최신 값)\n- 출처: {facts['source']}",
    )
    col3.metric("차이 (알트 ÷ 컨센 - 1)", facts["gap"], help="- 표시용. 판정은 차이가 아니라 예상 범위로 한다")
    col4.metric("판정", facts["verdict"], help="- 컨센서스가 알트 예상 범위(하한\\~상한) 안이면 부합, 경계값은 부합")

    lines = [f"- 판정 근거: {_VERDICT_NOTES.get(facts['verdict'], facts['verdict'])}"]
    if view["timepoint"] in _TIMEPOINT_NOTES:
        lines.append(f"- 시점: {_TIMEPOINT_NOTES[view['timepoint']]}")
    if view["timepoint_note"]:
        lines.append(f"- 주의: {view['timepoint_note']}")
    if comparison["wide_band"]:
        lines.append(f"- 주의: 예상 범위 폭 {facts['band_width']} (검증 기준 30%p 초과) → 판정 확신 낮음")
    actual = view["actual"]
    if actual["status"] == "ok":
        lines.append(
            f"- 실적 발표됨: 실제 {backend.trillion_text(actual['actual_krw'])}, 알트 오차 {facts['actual_error']}, "
            f"실적은 알트 {actual['position']} (알트 값은 지금 자료로 다시 계산한 {backend.POSTHOC_NOTE} 값)"
        )
    lines.append(f"- 출처: {facts['source']}, 기준일 {facts['consensus_date']} (판정 대상은 주가가 아닌 매출)")
    st.markdown("\n".join(lines))
    _show_consensus_band(view, result)
    window = _show_consensus_timeline(view, result)
    _show_quarter_track(result)
    with st.expander(_consensus_records_label(window)):
        st.dataframe(backend.consensus_display_table(backend.consensus_window_history(view, result)), hide_index=True)


def _consensus_records_label(window: dict | None) -> str:
    """컨센서스 기록 expander 제목을 만든다 (기간이 없거나 FQ1 전이면 None 대신 안내 문구)."""
    start = window.get("start") if isinstance(window, dict) else None
    end = window.get("end") if isinstance(window, dict) else None
    if not start or not end:
        return "컨센서스 기록 (기간 정보 없음)"
    if start > end:
        return "컨센서스 기록 (아직 FQ1 기간 전)"
    return f"컨센서스 기록 ({start}\\~{end}, 이 분기가 FQ1인 기간)"


def _load_consensus_view(result: dict, show_errors: bool = True) -> dict | None:
    """backend.run_consensus를 부르고, 파일이 없거나 잘못됐으면 (show_errors면 안내를 보여 주고) None을 돌려준다."""
    try:
        return backend.run_consensus(result["forecast"], result["as_of"], actuals=result.get("actuals"))
    except FileNotFoundError:
        if show_errors:
            st.warning("- 컨센서스 파일(data/consensus.csv) 없음 → convert_fnguide.py로 만든다")
        return None
    except ValueError as exc:
        if show_errors:
            st.error(f"**컨센서스 파일 읽기 실패**\n\n- 원인: {_md_plain(exc)}\n- 확인할 곳: data/consensus.csv", icon="🚫")
        return None


def _show_consensus_band(view: dict, result: dict) -> None:
    """알트 예상 범위 막대 위에 알트 추정과 컨센서스를 점으로 그린다."""
    forecast, consensus = result["forecast"], view["consensus"]
    band = [{"from": forecast["lower_krw"] / 1e12, "to": forecast["upper_krw"] / 1e12, "row": "매출(조 원)"}]
    points = [
        {"name": "알트 추정", "value": forecast["estimate_krw"] / 1e12, "row": "매출(조 원)"},
        {"name": f"컨센서스({consensus['consensus_date']})", "value": consensus["consensus_revenue_krw"] / 1e12,
         "row": "매출(조 원)"},
    ]
    bar = alt.Chart(alt.Data(values=band)).mark_bar(height=26, opacity=0.25, color="#4C78A8").encode(
        x=alt.X("from:Q", title="매출 (조 원), 음영 = 알트 예상 범위", scale=alt.Scale(zero=False)),
        x2="to:Q",
        y=alt.Y("row:N", title=None, axis=None),
    )
    dots = alt.Chart(alt.Data(values=points)).mark_point(size=180, filled=True).encode(
        x="value:Q",
        y=alt.Y("row:N", axis=None),
        color=alt.Color("name:N", title=None, scale=alt.Scale(range=["#4C78A8", "#E45756"])),
        shape=alt.Shape("name:N", title=None),
        tooltip=[alt.Tooltip("name:N", title="구분"), alt.Tooltip("value:Q", title="매출(조 원)", format=",.1f")],
    )
    st.altair_chart((bar + dots).properties(height=90), width="stretch")


_TIMELINE_KINDS = ["컨센서스", "알트 추정", "증권사"]
_TIMELINE_COLORS = ["#E45756", "#4C78A8", "#7F7F7F"]  # 그래프에 있는 종류만 범례에 넣는다


def _show_consensus_timeline(view: dict, result: dict) -> dict:
    """이 분기가 FQ1이었던 기간의 일별 컨센서스, 알트 추정 가로선, 증권사 리포트 추정 점을 한 그래프로 그린다.

    리포트 점은 F 구역과 같은 backend.run_reports 결과를 조용히 읽어 얹는다 (리포트 파일 오류는 F 구역이 알린다).

    Returns:
        backend.consensus_window 결과 (기록 표 제목에 기간을 쓰려고 돌려준다).
    """
    window = backend.consensus_window(view, result)
    reports_view = _load_reports_view(result, show_errors=False)
    timeline = backend.consensus_timeline_table(view, reports_view, result)
    notes = [f"- {note}" for note in window["notes"]]
    if len(timeline) == 0:
        if notes:
            st.caption("\n".join(notes))
        return window
    st.markdown(f"**{view['quarter']} 매출 컨센서스 추이 ({window['start']}\\~{window['end']}, 이 분기가 FQ1인 기간)**")
    shown = [(kind, hue) for kind, hue in zip(_TIMELINE_KINDS, _TIMELINE_COLORS) if (timeline["kind"] == kind).any()]
    color = alt.Color("kind:N", title=None, scale=alt.Scale(domain=[kind for kind, _ in shown], range=[hue for _, hue in shown]))
    base = alt.Chart(timeline).encode(
        x=alt.X("date:T", title="기준일 / 발간일", axis=alt.Axis(format="%m/%d")),
        y=alt.Y("revenue_trillion:Q", title="분기 매출 (조 원)", scale=alt.Scale(zero=False)),
        color=color,
        tooltip=[alt.Tooltip("name:N", title="이름"), alt.Tooltip("date:T", title="날짜", format="%Y-%m-%d"),
                 alt.Tooltip("revenue_trillion:Q", title="조 원", format=",.2f")],
    )
    layers = [
        base.transform_filter(alt.datum.kind == "컨센서스").mark_line(interpolate="step-after"),
        base.transform_filter(alt.datum.kind == "알트 추정").mark_line(strokeDash=[6, 4]),
        base.transform_filter(alt.datum.kind == "증권사").mark_circle(size=120, opacity=0.9),
        base.transform_filter(alt.datum.kind == "증권사").mark_text(dx=8, align="left", fontSize=11).encode(
            text="name:N", color=alt.value("#555555")
        ),
    ]
    st.altair_chart(alt.layer(*layers).properties(height=300), width="stretch")
    basis = f"{window['start_basis']} {window['start']}부터"
    lines = [f"- 컨센서스: FnGuide 일별 FQ1 값 ({basis}, 자료 마지막 날 {window['last_data_date'] or '-'})"]
    alt_name = f"{backend.POSTHOC_NOTE} 값" if window["posthoc"] else f"{result['as_of']} 예측 값"
    lines.append(f"- 알트 추정: {alt_name}을 기간 전체에 가로선으로 표시")
    if reports_view is not None and reports_view["summary"]["status"] == "ok":
        shown = int((timeline["kind"] == "증권사").sum())
        hidden = reports_view["summary"]["count"] - shown
        lines.append(f"- 증권사 점: ③ 리포트 종합의 증권사별 최신 추정 {shown}건" + (f" (기간 밖 {hidden}건은 ③ 표에만)" if hidden else ""))
    st.caption("\n".join(lines + notes))
    return window


def _show_quarter_track(result: dict) -> None:
    """과거 분기의 t3 시점 실제 매출, 알트 추정(범위), 컨센서스와 예측 대상 분기의 현재 값을 그래프와 사후 검증 표로 보여 준다.

    과거 분기(t3 사후 재계산)는 채운 점과 선, 예측 대상 분기(실적 발표 전 현재 예측)는 속이 빈 마름모와 점선 범위로
    구분한다. 두 종류는 기준 시점이 달라 선으로 잇지 않는다.
    """
    track = backend.quarter_track_table(result)
    if len(track) == 0:
        return
    st.markdown("**분기별 실제 매출 / 알트 추정 / 컨센서스**")
    long = backend.track_chart_long(track)
    labels = list(backend.TRACK_SERIES_LABELS.values())
    color = alt.Color("series:N", title=None, scale=alt.Scale(domain=labels, range=["#333333", "#4C78A8", "#E45756"]))
    tooltip = [alt.Tooltip("quarter:O", title="분기"), alt.Tooltip("series:N", title="구분"),
               alt.Tooltip("stage:N", title="기준"), alt.Tooltip("trillion:Q", title="조 원", format=",.2f")]
    x = alt.X("quarter:O", title="분기")
    y = alt.Y("trillion:Q", title="매출 (조 원)")
    past = alt.Chart(long).transform_filter(alt.datum.stage == backend.STAGE_T3)
    current = alt.Chart(long).transform_filter(alt.datum.stage == backend.STAGE_CURRENT)
    alt_only = alt.datum.series == labels[1]
    layers = [
        past.transform_filter(alt_only).mark_rule(opacity=0.5, strokeWidth=6).encode(
            x=x, y="lower:Q", y2="upper:Q", color=color),
        current.transform_filter(alt_only).mark_rule(opacity=0.6, strokeWidth=2, strokeDash=[4, 3]).encode(
            x=x, y="lower:Q", y2="upper:Q", color=color),
        past.mark_line(point=alt.OverlayMarkDef(filled=True, size=50)).encode(x=x, y=y, color=color, tooltip=tooltip),
        current.mark_point(shape="diamond", filled=False, size=150, strokeWidth=2).encode(
            x=x, y=y, color=color, tooltip=tooltip),
    ]
    st.altair_chart(alt.layer(*layers).properties(height=300), width="stretch")
    summary = backend.track_summary(track)
    st.dataframe(backend.track_display_table(track), hide_index=True)
    st.caption(
        "- 채운 점과 선: 실적이 나온 분기를 t3(분기 종료 다음 달 16일) 시점으로 지금 자료로 다시 계산한 값 (사후 재계산). "
        "컨센서스는 t3 직전 영업일 값, 알트는 3개월 수출 반영 값\n"
        "- 속이 빈 마름모와 점선 범위: 실적 발표 전 예측 대상 분기의 현재 값 (알트는 지금 반영된 개월 수 기준, "
        "컨센서스는 예측 실행일 이전 최신 값). 기준 시점이 달라 선으로 잇지 않음\n"
        f"- 사후 검증 요약(검증 기준 평가 기간 {_md_tilde(summary['eval_period'])} 중 자료가 있는 {summary['scored']}/"
        f"{summary['eval_total']}개 분기, {_md_tilde(summary['quarters'])}): 알트 판정 적중 {summary['alt_hits']}개, "
        f"'항상 부합' 기준선 {summary['baseline_hits']}개 (보고용, 합격 기준 아님)\n"
        "- 실적 서프라이즈: 실적 ÷ 컨센서스 - 1이 ±5.3%(검증 기준의 t3 컨센서스 MAPE) 밖이면 상회 또는 하회"
    )
    if summary["scored"] < summary["eval_total"]:
        st.caption(
            "- 평가 기간 전체를 채우려면 2021-01부터의 수출, 환율 자료가 필요: "
            "`python backend.py --full-refresh --start 2021-01`"
        )


def _md_tilde(text: str) -> str:
    """마크다운에서 "~"가 취소선으로 바뀌지 않게 이스케이프한다."""
    return str(text).replace("~", "\\~")


# =============================================================================
# F. 리포트 종합 (Must ③: 조원이 정리해 올린 data/reports.csv)
# =============================================================================
def render_reports(result: dict | None) -> None:
    """증권사 리포트 추정을 증권사별 최신 1건으로 모아 요약 지표, 핵심 정리, 비교 차트, 표로 보여 준다.

    계약:
        result: render_forecast()의 반환값. None이면 안내만 보여 준다.
        자료는 조원이 리포트를 내려받아 AI로 정리하고 원문과 대조해 올린 data/reports.csv뿐이다
        (앱은 리포트를 수집하거나 LLM을 부르지 않는다). 분기는 사이드바의 대상 분기를 그대로 쓴다.
        실적이 발표된 분기는 발표 전날까지 발간된 리포트만 집계한다 (backend.run_reports).
        매출 추정 외에 '수출 환산(억 달러)'도 함께 보여 준다: 알트가 쓴 '분기 수출 1달러당 매출'로
        각 추정(증권사, 컨센서스)을 그 매출에 필요한 생산 거점 분기 수출로 바꾼 값이다.
        session_state는 쓰지 않는다. 위젯 key는 reports_로 시작한다.
        key_point는 st.dataframe으로만 보여 준다 (마크다운으로 해석하지 않음).
    """
    st.subheader("③ 증권사 리포트 종합")
    if result is None:
        st.info("- 매출 예측 결과 없음 → 리포트 비교 불가")
        return
    view = _load_reports_view(result, show_errors=True)
    if view is None:
        return
    facts, summary, export = view["facts"], view["summary"], view["export"]
    scope = _reports_scope_note(view)
    if summary["status"] != "ok":
        st.info(
            f"- {facts['quarter']} 리포트 미등록 → data/reports.csv에 그 분기 행 추가 (README '증권사 리포트 정리' 절차)\n"
            f"- {scope}"
        )
        return
    consensus_view = _load_consensus_view(result, show_errors=False)
    alt_estimate = result["facts"]["estimate"] if result["status"] == "ok" else "-"

    st.markdown("**매출 기준**")
    col1, col2, col3, col4 = st.columns([0.8, 1, 1.6, 1])
    col1.metric("리포트", facts["count"], help=f"- 증권사별 최신 1건만 집계\n- 최신 발간일: {facts['latest_date']}")
    col2.metric("리포트 추정 평균", facts["mean"])
    col3.metric("최저~최고", facts["range"])
    col4.metric("알트 추정", alt_estimate)

    if export["available"]:
        consensus_export = "-"
        if consensus_view is not None and consensus_view["consensus"]["status"] == "ok":
            consensus_export = backend.export_text(
                consensus_view["consensus"]["consensus_revenue_krw"] / export["krw_per_export_usd"]
            )
        st.markdown("**수출 기준 (생산 거점 분기 수출로 환산)**")
        col1, col2, col3, col4 = st.columns(4)
        col1.metric(
            "알트 분기 수출 추정",
            backend.export_text(export["alt_quarter_export_usd"]),
            help=f"- 반영 {export['months_available']}개월 수출 × 3 ÷ 반영 개월",
        )
        col2.metric("컨센서스 함의 수출", consensus_export, help="- 매출 컨센서스 ÷ 알트 '수출 1달러당 매출'")
        col3.metric("리포트 평균 함의 수출", backend.export_text(export["mean_export_usd"]))
        col4.metric(
            "수출 1달러당 매출",
            f"{export['krw_per_export_usd']:,.0f}원",
            help="- 알트 예상 매출 ÷ 알트 분기 수출 추정 (= 적용 비율 × 분기 평균 환율)",
        )
        st.caption("- 함의 수출 = 그 매출이 나오려면 필요한 이천, 청주 분기 수출 (알트 환산 계수 기준, 참고값)")

    highlights = backend.reports_highlights(view, consensus_view, result)
    if highlights:
        with st.container(border=True):
            st.markdown("**핵심 정리**")
            st.markdown("\n".join(f"- {_md_tilde(item)}" for item in highlights))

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
        column_config={"원문": st.column_config.LinkColumn("원문", display_text=r"https?://(?:www\.)?([^/]+)")},
    )
    lines = [
        f"- {scope}",
        "- 핵심 포인트: 조원이 리포트 원문을 AI로 정리한 한 줄 요약 (원문은 링크로만 연결, 투자의견과 목표주가 미표시)",
    ]
    if "확인" in table.columns:
        lines.append("- 확인 전: 아직 원문과 대조하지 않은 행 (checked_by 확인필요) → 대조한 조원 ID로 바꿔 커밋")
    if "점검" in table.columns:
        lines.append(
            "- 점검: 직전 분기 실적의 0.5\\~2배, 발간일 컨센서스 ±20%, 증권사 중앙값 ±15% 밖(3건 이상일 때) → "
            "원문에서 숫자, 단위, 분기 다시 확인 (경고만, 집계에는 포함)"
        )
    st.caption("\n".join(lines))


def _load_reports_view(result: dict, show_errors: bool) -> dict | None:
    """backend.run_reports를 부르고, 파일이 없거나 잘못됐으면 (show_errors면 안내를 보여 주고) None을 돌려준다."""
    try:
        return backend.run_reports(result["target_quarter"], result["as_of"], forecast_result=result)
    except FileNotFoundError:
        if show_errors:
            st.warning("- 리포트 파일(data/reports.csv) 없음 → 열 이름 줄만 있는 파일이라도 둔다")
        return None
    except ValueError as exc:
        if show_errors:
            st.error(
                f"**리포트 파일 읽기 실패**\n\n- 원인: {_md_plain(exc)}\n- 확인할 곳: data/reports.csv "
                "(`python backend.py --check-reports`로 같은 검사를 커밋 전에 돌릴 수 있음)",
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
    return f"집계 범위: 예측 실행일 {view['cutoff']}까지 발간된 리포트"


def _show_reports_chart(table: object) -> None:
    """증권사 추정, 컨센서스, 알트 추정을 매출 축 위의 점으로 그린다 (툴팁에 수출 환산)."""
    if len(table) == 0:
        return
    chart = (
        alt.Chart(table)
        .mark_circle(size=220)
        .encode(
            x=alt.X("revenue_trillion:Q", title="분기 매출 추정 (조 원)", scale=alt.Scale(zero=False)),
            y=alt.Y("name:N", title=None, sort=alt.EncodingSortField(field="revenue_trillion", order="descending")),
            color=alt.Color(
                "kind:N",
                title="구분",
                scale=alt.Scale(domain=["증권사", "컨센서스", "알트 추정"], range=["#9AA5B1", "#E45756", "#4C78A8"]),
            ),
            tooltip=[
                alt.Tooltip("name:N", title="이름"),
                alt.Tooltip("date:N", title="기준일"),
                alt.Tooltip("revenue_trillion:Q", title="매출(조 원)", format=",.1f"),
                alt.Tooltip("export_100m_usd:Q", title="수출 환산(억 달러)", format=",.1f"),
            ],
        )
        .properties(height=36 * len(table) + 40)
    )
    st.altair_chart(chart, width="stretch")


# =============================================================================
# C. 수출 현황 (담당: 신해성)
# =============================================================================
def render_exports(upload: dict) -> None:
    """업로드 반영 지표와 월별 수출 추이를 표시한다.

    계약:
        upload: load_upload()의 반환값.
        차트 자료는 imported["exports"]의 전체 병합 표를 사용한다.
        반환값은 None이다.

    데이터 가공과 단위 변환은 backend에 위임한다.
    기간은 달력상 기간이 아니라 자료가 있는 최근 관측월 수를 뜻한다.
    """
    imported = upload["imported"]

    st.subheader("생산 거점 수출 현황 (이천시 · 청주시)")
    st.caption("메모리 반도체 HS 854232 · 업로드 반영 결과와 월별 추이")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("올린 행", f"{imported['raw_rows']:,}행", help="- 업로드한 CSV 전체 행 수")
    col2.metric("정제 후 반영된 행", f"{imported['clean_rows']:,}행", help="- 대상 지역·품목으로 정제한 행 수")
    col3.metric("새로 추가된 행", f"{imported['added']:,}행", help="- 저장 표에 없던 월·지역·품목 행 수")
    col4.metric("기존 행 갱신", f"{imported['updated']:,}행", help="- 저장 표에 이미 있어 새 값으로 교체한 행 수")

    st.markdown(
        "- 같은 월·지역·품목: 새 값으로 갱신 / 없던 달: 추가\n"
        "- 예: 2026-09까지 저장된 상태에서 2026-10까지 든 파일 업로드 → 10월 이천시·청주시 2행 추가, 나머지 갱신\n"
        "- 위 지표 = 업로드 반영 결과 / 사이드바 필터 = 차트에만 적용"
    )

    # 다른 구역의 상태는 변경하지 않는다.
    if "exports_months" not in st.session_state:
        st.session_state["exports_months"] = backend.CHART_MONTHS

    months = st.sidebar.slider(
        "차트 기간 (최근 관측월 수)",
        min_value=6,
        max_value=36,
        key="exports_months",
        help="- 자료가 있는 마지막 N개 월 표시\n- 누락된 달은 채우지 않음",
    )

    table = backend.exports_chart_table(imported["exports"], last_months=months)

    if len(table) == 0:
        st.info("- 차트로 표시할 이천시·청주시 수출 자료 없음")
        return

    options = list(table.columns)

    if "exports_regions" not in st.session_state:
        st.session_state["exports_regions"] = options
    else:
        # 데이터가 아니라 위젯의 선택 상태만 정리한다.
        st.session_state["exports_regions"] = [
            region for region in st.session_state["exports_regions"] if region in options
        ]

    regions = st.sidebar.multiselect("차트에 표시할 지역", options=options, key="exports_regions")

    if not regions:
        st.info("- 사이드바에서 지역 1개 이상 선택 필요")
        return

    st.caption(
        f"표시 구간 {table.index[0]} ~ {table.index[-1]} · 최근 관측월 {months}개 요청 / 실제 {len(table)}개 월 · "
        "단위 억 달러 · 출처 관세청 시군구별 수출"
    )

    chart = (
        alt.Chart(backend.exports_chart_long(imported["exports"], last_months=months))
        .transform_filter(alt.FieldOneOfPredicate(field="region", oneOf=regions))
        .mark_line(point=True)
        .encode(
            x=alt.X("ym:O", title="월"),
            y=alt.Y("export_100m_usd:Q", title="수출 (억 달러)", axis=alt.Axis(format=",.1f")),
            color=alt.Color("region:N", title="지역"),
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
# D. 브리프와 상세 표 (담당: 이다현)
# =============================================================================
def render_details(upload: dict, result: dict | None) -> None:
    """브리프와 원본, 정제, 분기 집계, 예측 이력 표를 보여 준다.

    계약:
        upload: load_upload()의 반환값
        result: render_forecast()의 반환값. None이면 예측에 딸린 부분(브리프, 분기 집계, 예측 이력)은 건너뛴다
    """
    st.subheader("브리프와 상세 자료")
    if result is None:
        st.info("- 예측 실행 실패 → 브리프, 분기 집계, 예측 이력 표시 불가")
    elif result["status"] == "ok":
        brief = result["brief"]
        with st.container(border=True):
            st.markdown(f"**{result['target_quarter']} 요약 브리프**")
            items = [line.strip() for line in brief.splitlines() if line.strip()]
            st.markdown("\n".join(f"- {item}" for item in items).replace("~", "\\~"))
            if brief.startswith("[MOCK]"):
                st.caption(
                    "- [MOCK] = USE_MOCK=true 상태의 고정 문장 틀 예시\n"
                    "- .env에서 USE_MOCK=false → 실제 Claude 작성 문장"
                )
            _show_llm_status(result.get("llm"))

    tab_clean, tab_quarter, tab_history, tab_raw = st.tabs(["정제된 수출 자료", "분기 집계", "예측 이력", "올린 원본 CSV"])

    with tab_clean:
        st.caption("- 이천시·청주시 HS 854232 월별 수출 (저장 자료 + 이번 업로드 전체)")
        st.dataframe(backend.exports_display_table(upload["imported"]["exports"]), hide_index=True)

    with tab_quarter:
        if result is None:
            st.info("- 예측 결과 없음 → 분기 집계 표시 불가")
        else:
            st.caption("- 두 지역 수출이 모두 있는 달만 더한 분기 합계 + 분기 평균 환율")
            st.dataframe(backend.quarterly_display_table(result["quarterly"]), hide_index=True)

    with tab_history:
        if result is None:
            st.info("- 예측 결과 없음 → 예측 이력 표시 불가")
        else:
            st.caption(f"- {result['target_quarter']} 예측 실행 기록 · 같은 날 다시 실행하면 그날 값 덮어씀")
            st.dataframe(backend.history_display_table(result["history"]), hide_index=True)

    with tab_raw:
        st.caption("- 올린 CSV 원본 그대로 (다른 지역·품목 행 포함)")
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
# 실행 순서 (담당: 강민규). 기능 담당은 자기 구역 호출 한 줄만 try 안에 더한다 (A → B → E → F → C → D)
# 예상하지 못한 예외(코드 실수)는 여기 한 곳에서만 잡는다 (보안 체크리스트 7-a). 화면에는 일반 안내만 보이고
# Traceback은 로그(로컬 터미널, Cloud 로그)에만 남긴다. Community Cloud는 showErrorDetails를 고정해 설정으로는 숨길 수 없다.
# st.stop(), st.rerun()은 Exception이 아닌 BaseException을 상속하므로 이 처리에 걸리지 않는다.
# 각 구역의 예상한 오류(ValueError, FileNotFoundError)는 지금처럼 구역 안에서 원인과 고치는 방법을 보여 준다.
# =============================================================================
try:
    upload = load_upload()
    result = render_forecast(upload)
    render_consensus(result)
    render_reports(result)
    render_exports(upload)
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
