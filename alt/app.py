"""알트(ALT) 대시보드: Streamlit 화면.

실행: 폴더 안에서 streamlit run app.py

이 파일은 처음부터 끝까지 돌아가는 골격이다. 네 구역 함수가 이미 최소한으로 동작하므로
각 담당자는 다른 사람의 구현을 기다리지 않고 자기 함수의 본문만 바꾸면 된다.
각 함수 docstring의 '계약'은 다른 구역이 믿고 쓰는 약속이라, 바꾸려면 팀과 먼저 합의한다.

[팀 규칙]
1. 자기 구역만 고친다: 자기 함수의 본문과 docstring, 그리고 자기 함수 바로 아래에 둘 _로 시작하는 보조 함수.
   def 줄(함수 이름, 매개변수)과 맨 아래 '실행 순서' 구역은 바꾸지 않는다.
2. 데이터 가공은 backend 함수 호출로만 한다. 이 파일에서 pandas를 import하지 않는다.
3. 맨 위 import 줄은 여럿이 고치면 충돌이 나므로, 새 import가 필요하면 팀 채팅에 먼저 말한다.
4. 위젯 key와 session_state 키는 자기 구역 접두어로 시작한다: upload_, forecast_, consensus_, exports_, details_
   (같은 key가 두 번 그려지면 DuplicateWidgetID 오류가 난다)
"""

import altair as alt
import streamlit as st

import backend

st.set_page_config(page_title="알트(ALT) 대시보드", layout="wide")
st.title("알트(ALT): 기업 매출 분석 종합 서비스")
st.caption("첫 사례: SK하이닉스")
st.caption(backend.DISCLAIMER)


# =============================================================================
# A. 업로드와 입력 방어 (담당: 조현모)
# =============================================================================
def load_upload() -> dict:
    """수출 CSV를 받아 backend로 정제하고, 다른 구역이 쓸 업로드 결과를 돌려준다.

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
        - 처리할 수 없는 파일은 backend가 ValueError로 알린다(필수 열 누락, 월이나 지역 형식 오류, 빈 파일,
          읽을 수 없는 인코딩, CSV 형식 오류). 그 파일은 저장되지 않으므로 원인과 고치는 방법을 보여 주고 멈춘다.
          그 밖의 예외는 코드 실수일 수 있어 잡지 않는다.
    """
    st.subheader("수출 자료 업로드")
    if "upload_key" not in st.session_state:  # 초기화 관용구: 세션에서 처음 한 번만 만든다
        st.session_state.upload_key = None
        st.session_state.upload_result = None

    uploaded = st.file_uploader(
        "시군구별 수출 CSV를 끌어다 놓으세요",
        type="csv",
        key="upload_file",
        help="관세청 시군구별 품목별 수출입실적 원자료(priodTitle, sggNm, expUsdAmt 열) 또는 "
        "같은 내용을 한글 열 이름(기간, 시군구, 수출금액)으로 담은 CSV. UTF-8과 cp949(엑셀 기본)를 읽습니다.",
    )
    if uploaded is None:
        st.info(
            "**이천시, 청주시의 메모리 반도체(HS 854232) 월별 수출 CSV를 올리면 분석이 시작됩니다.**\n\n"
            "| 필요한 열 | 관세청 원자료 이름 | 한글 이름 예 |\n"
            "|---|---|---|\n"
            "| 월 | priodTitle (예: 2026.08) | 기간, 년월 |\n"
            "| 지역 | sggNm (예: 경기도 이천시) | 시군구, 지역 |\n"
            "| 수출금액 | expUsdAmt (천 달러) | 수출금액, 수출금액(천달러) |\n\n"
            "품목 코드(hsSgn)와 수집일(collected_at)은 없어도 됩니다. "
            "예시 파일은 `samples/exports_normal.csv`이고, 원자료는 공공데이터포털의 "
            "'관세청_시군구별 품목별 수출입실적'에서 받을 수 있습니다."
        )
        st.stop()

    upload_key = (uploaded.name, uploaded.size)
    if st.session_state.upload_key != upload_key:  # 새 파일일 때만 정제하고 저장한다
        try:
            raw = backend.read_uploaded_csv(uploaded)  # UTF-8로 못 읽으면 seek(0) 후 cp949로 다시 읽는다
            imported = backend.import_exports(raw)
        except ValueError as exc:
            _show_upload_error(uploaded.name, exc)
            st.stop()
        st.session_state.upload_result = {"key": upload_key, "raw": raw, "imported": imported}
        st.session_state.upload_key = upload_key

    upload = st.session_state.upload_result
    imported = upload["imported"]
    if imported["clean_rows"] == 0:
        stored_note = (
            "아래 화면은 이전에 저장된 수출 자료로 그립니다."
            if len(imported["exports"]) > 0
            else "저장된 수출 자료도 없어 아래 지표와 차트가 비어 있을 수 있습니다."
        )
        st.warning(
            f"{uploaded.name}에는 이천시, 청주시의 메모리 반도체(HS 854232) 행이 없어 새로 반영된 자료가 없습니다. "
            + stored_note
        )
    else:
        st.caption(
            f"{uploaded.name}: {imported['raw_rows']:,}행 중 {imported['clean_rows']:,}행을 저장된 수출 자료에 반영했습니다."
        )
    return upload


_UPLOAD_ERROR_HINTS = {
    "필수 열 누락": "첫 줄의 열 이름에 월(priodTitle 또는 기간), 지역(sggNm 또는 시군구), "
    "수출금액(expUsdAmt 또는 수출금액)이 모두 있는지 확인해 주세요. 괄호 안 '원자료 열'이 이 파일에서 읽은 열입니다.",
    "월 형식 오류": "월 값은 2026.08, 2026-08, 202608처럼 연도 4자리와 월이 함께 있어야 합니다.",
    "지역 형식 오류": "지역 열에 '경기도 이천시', '충청북도 청주시'처럼 이천시나 청주시 행이 있는지 확인해 주세요.",
    "빈 파일": "파일이 비어 있습니다. 내려받기가 끝난 파일인지 확인해 주세요.",
    "인코딩 오류": "엑셀에서 '다른 이름으로 저장 > CSV UTF-8(쉼표로 분리)'로 다시 저장해 주세요.",
    "CSV 형식 오류": "쉼표로 구분된 CSV인지 확인해 주세요. 엑셀 파일(.xlsx)의 확장자만 바꾼 파일은 읽을 수 없습니다.",
    "용량 초과": "파일은 5MB, 10만 행까지 올릴 수 있습니다. 필요한 기간(예: 최근 2년)과 지역(이천시, 청주시)만 남겨 다시 저장해 주세요.",
}


def _show_upload_error(file_name: str, exc: ValueError) -> None:
    """처리할 수 없는 CSV의 원인 한 줄과 고치는 방법을 보여 준다 (backend 메시지 앞머리로 안내를 고른다)."""
    message = str(exc)
    hint = next(
        (text for prefix, text in _UPLOAD_ERROR_HINTS.items() if message.startswith(prefix)),
        "파일 내용과 형식을 확인해 주세요.",
    )
    st.error(f"**{file_name}** 파일을 처리하지 못했습니다.\n\n원인: {message}", icon="🚫")
    st.markdown(f"- 고치는 방법: {hint}\n- 이 파일의 내용은 저장하지 않았습니다. 고친 파일을 다시 올려 주세요.")


# =============================================================================
# B. 매출 예측 (담당: 신동훈)
# =============================================================================
def render_forecast(upload: dict) -> dict | None:
    """대상 분기를 고르게 하고 예측을 실행해 핵심 지표를 보여 준다.

    계약:
        upload: load_upload()의 반환값
        반환: backend.run_forecast의 결과 dict (D 구역이 브리프와 표에 쓴다). 예측을 실행하지 못했으면 None

    구현 메모:
        - 사이드바 selectbox로 대상 분기를 고른다. 목록은 backend.list_target_quarters(),
          기본값은 backend.default_target_quarter()이다.
        - session_state의 forecast_cache_key, forecast_result에 마지막으로 실행한 (업로드 key, 분기)와 결과를 둔다.
          다른 구역의 위젯을 움직여도 스크립트 전체가 다시 실행되는데, 그때마다 run_forecast를 다시 불러
          data/forecasts.csv에 같은 기록이 쌓이고 LLM을 다시 부르지 않기 위해서다.
        - 예측할 수 없는 분기(status가 "ok"가 아님)는 숫자 대신 result["brief"]의 안내 문장을 보여 준다.
        - run_forecast의 ValueError, FileNotFoundError는 st.error로 안내하고 None을 돌려준다.
        -오류가 나면 보관한 결과도 비워, 다른 위젯을 움직였을 때 예전 숫자가 다시 보이지 않게 한다.
        - 보관한 결과는 data 폴더의 파일이 바뀐 것을 모르므로, 사이드바 '최신 자료로 다시 예측' 버튼으로 새로 실행한다.  
    """
    st.subheader("매출 예측")
    if "forecast_cache_key" not in st.session_state:  # 초기화 관용구: 세션에서 처음 한 번만 만든다
        st.session_state.forecast_cache_key = None
        st.session_state.forecast_result = None

    quarter = _select_forecast_quarter()
    refresh = st.sidebar.button(
        "최신 자료로 다시 예측",
        key="forecast_refresh",
        help="data 폴더의 확정 매출(actuals.csv)이나 환율(fx.csv)을 바꿨을 때 눌러 주세요. "
        "같은 분기는 다시 계산하지 않고 보관한 결과를 보여 주기 때문입니다.",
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
        st.warning(f"**{quarter} 매출은 아직 추정할 수 없습니다.**\n\n{result['brief']}")
        if result["status"] == "no_data":
            st.caption(
                "수출 CSV를 올렸는데도 이 안내가 나오면 환율 자료(data/fx.csv)가 있는지 확인해 주세요. "
                "예측에는 수출과 환율이 모두 필요합니다."
            )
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
        help="수출 자료가 있는 분기와 진행 중인 분기를 고를 수 있습니다. "
        "기본값은 이천시와 청주시 수출이 모두 집계된 가장 최근 달의 분기입니다.",
    )


def _show_forecast_metrics(facts: dict) -> None:
    """facts의 표시용 문자열로 핵심 지표 4개와 판정 한 줄을 보여 준다."""
    col1, col2, col3, col4 = st.columns(4)
    col1.metric(
        f"{facts['quarter']} 예상 매출",
        facts["estimate"],
        help="최근 4개 분기의 '매출 ÷ 원화 환산 수출' 비율로 적용 비율을 정해 이번 분기 수출에 곱해 추정했습니다. "
        "적용 비율은 평균, 최근 값, 추세 연장 세 규칙 중 지난 분기들에서 오차가 가장 작았던 규칙으로 정합니다.",
    )
    col2.metric("예상 범위", facts["range"], help="같은 방식으로 과거 분기를 추정했을 때 오차의 60%가 들어온 폭을 중앙값 양쪽에 적용한 범위입니다. 반영된 수출 개월이 적을수록 넓어집니다.")
    col3.metric("직전 분기 대비", facts["qoq"], help="직전 분기 확정 매출과 비교한 예상 매출의 변화율입니다.")
    col4.metric(
        "반영된 수출 개월",
        facts["months"],
        help="이번 분기 3개월 중 수출 자료가 공표된 개월 수입니다. "
        "분기 3개월 중 아직 공표되지 않은 달이 있으면, 지금까지의 월평균으로 3개월치를 추정해 계산합니다.\n\n"
        "예: 10월, 11월 수출 합계가 80억 달러면 80 ÷ 2 × 3 = 120억 달러로 봅니다.\n\n"
        "반영된 달이 적을수록 추정이 불확실합니다.",
    )
    st.caption(f"수출 이상치 판정: {facts['anomaly']} · 지난 분기 가이던스와 비교: {facts['consistency']}")


def _show_forecast_error(quarter: str, exc: Exception) -> None:
    """run_forecast가 낸 오류의 원인과 확인할 곳을 보여 준다."""
    if isinstance(exc, FileNotFoundError):  # 원문에는 PC의 전체 경로와 영어 문장이 들어 있어 그대로 보여 주지 않는다
        st.error(f"**{quarter} 매출을 예측하지 못했습니다.**\n\n원인: 확정 분기 매출 파일(data/actuals.csv)을 찾을 수 없습니다.", icon="🚫")
        st.markdown("- 확인할 곳: 저장소 `alt/data` 폴더 안에 `actuals.csv`가 있는지, 이름이 바뀌지 않았는지 확인해 주세요.")
    else:  # backend의 ValueError 문장은 '필수 열 누락: ...'처럼 한국어 한 줄이라 그대로 보여 준다
        st.error(f"**{quarter} 매출을 예측하지 못했습니다.**\n\n원인: {exc}", icon="🚫")
        st.markdown("- 확인할 곳: `data/actuals.csv`의 형식이나 `data/transcripts/`의 컨콜 파일 인코딩을 확인해 주세요.")
    st.markdown("- 파일을 고친 뒤 사이드바의 '최신 자료로 다시 예측'을 눌러 주세요.")



# =============================================================================
# E. 컨센서스 비교 (기능 1: FnGuide 분기 컨센서스)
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
    st.subheader("컨센서스 비교")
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
            f"실적은 알트 {actual['position']} · 알트 값은 지금 자료로 다시 계산한 {backend.POSTHOC_NOTE} 값"
        )
    lines.append(f"- 출처: {facts['source']} · 기준일 {facts['consensus_date']} · 판정 대상은 주가가 아닌 매출")
    st.markdown("\n".join(lines))
    _show_consensus_band(view, result)
    window = _show_consensus_timeline(view, result)
    _show_quarter_track(result)
    with st.expander(f"컨센서스 기록 ({window['start']}\\~{window['end']}, 이 분기가 FQ1인 기간)"):
        st.dataframe(backend.consensus_display_table(backend.consensus_window_history(view, result)), hide_index=True)


def _load_consensus_view(result: dict) -> dict | None:
    """backend.run_consensus를 부르고, 파일이 없거나 잘못됐으면 안내를 보여 주고 None을 돌려준다."""
    try:
        return backend.run_consensus(result["forecast"], result["as_of"], actuals=result.get("actuals"))
    except FileNotFoundError:
        st.warning("- 컨센서스 파일(data/consensus.csv) 없음 → convert_fnguide.py로 만든다")
        return None
    except ValueError as exc:
        st.error(f"**컨센서스 파일 읽기 실패**\n\n- 원인: {exc}\n- 확인할 곳: data/consensus.csv", icon="🚫")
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
        x=alt.X("from:Q", title="매출 (조 원) · 음영 = 알트 예상 범위", scale=alt.Scale(zero=False)),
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

    증권사 점은 기능 2(리포트 종합)가 reports_view를 넘기면 함께 그려진다. 지금은 None을 넘긴다.

    Returns:
        backend.consensus_window 결과 (기록 표 제목에 기간을 쓰려고 돌려준다).
    """
    window = backend.consensus_window(view, result)
    reports_view = None  # 기능 2(리포트 종합)를 합칠 때 backend.run_reports 결과로 바꾼다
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
    st.markdown("**분기별 실제 매출 · 알트 추정 · 컨센서스**")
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
        "컨센서스는 예측 실행일 이전 최신 값). 기준 시점이 달라 선으로 잇지 않는다\n"
        f"- 사후 검증 요약(검증 기준 평가 기간 {_md_tilde(summary['eval_period'])} 중 자료가 있는 {summary['scored']}/"
        f"{summary['eval_total']}개 분기, {_md_tilde(summary['quarters'])}): 알트 판정 적중 {summary['alt_hits']}개 · "
        f"'항상 부합' 기준선 {summary['baseline_hits']}개 (보고용, 합격 기준 아님)\n"
        "- 실적 서프라이즈: 실적 ÷ 컨센서스 - 1이 ±5.3%(검증 기준의 t3 컨센서스 MAPE) 밖이면 상회·하회"
    )
    if summary["scored"] < summary["eval_total"]:
        st.caption(
            "- 평가 기간 전체를 채우려면 2021-01부터의 수출·환율 자료가 필요: "
            "`python backend.py --full-refresh --start 2021-01`"
        )


def _md_tilde(text: str) -> str:
    """마크다운에서 "~"가 취소선으로 바뀌지 않게 이스케이프한다."""
    return str(text).replace("~", "\\~")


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

    st.subheader("이천시 · 청주시 수출 현황")
    st.caption("메모리 반도체 HS 854232 | 업로드 반영 결과와 월별 추이")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "올린 행",
        f"{imported['raw_rows']:,}행",
        help="업로드한 CSV의 전체 행 수입니다.",
    )
    col2.metric(
        "정제 후 반영된 행",
        f"{imported['clean_rows']:,}행",
        help="백엔드에서 대상 지역과 품목으로 정제한 행 수입니다.",
    )
    col3.metric(
        "새로 추가된 행",
        f"{imported['added']:,}행",
        help="이번 업로드에서 저장 표에 없던 월·지역·품목의 행 수입니다.",
    )
    col4.metric(
        "기존 행 갱신",
        f"{imported['updated']:,}행",
        help="이번 업로드의 키가 저장 표에 이미 있어 새 행으로 교체한 수입니다.",
    )

    st.caption(
        "같은 월·지역·품목이 이미 저장돼 있으면 새 값으로 갱신하고, 없던 달이면 추가합니다. "
        "예: 2026-09까지 저장된 상태에서 2026-10까지 든 파일을 올리면 10월의 이천시·청주시 2행이 추가되고 나머지는 갱신됩니다."
    )
    st.caption("위 지표는 업로드 반영 결과이며, 아래 필터는 차트에만 적용됩니다.")

    # 다른 구역의 상태는 변경하지 않는다.
    if "exports_months" not in st.session_state:
        st.session_state["exports_months"] = backend.CHART_MONTHS

    months = st.sidebar.slider(
        "차트 기간 (최근 관측월 수)",
        min_value=6,
        max_value=36,
        key="exports_months",
        help="자료가 있는 마지막 N개 월을 표시합니다. 누락된 달은 채우지 않습니다.",
    )

    table = backend.exports_chart_table(
        imported["exports"],
        last_months=months,
    )

    if len(table) == 0:
        st.info("차트로 표시할 이천시·청주시 수출 자료가 없습니다.")
        return

    options = list(table.columns)

    if "exports_regions" not in st.session_state:
        st.session_state["exports_regions"] = options
    else:
        # 데이터가 아니라 위젯의 선택 상태만 정리한다.
        st.session_state["exports_regions"] = [
            region
            for region in st.session_state["exports_regions"]
            if region in options
        ]

    regions = st.sidebar.multiselect(
        "차트에 표시할 지역",
        options=options,
        key="exports_regions",
    )

    if not regions:
        st.info("사이드바에서 지역을 하나 이상 선택해 주세요.")
        return

    st.caption(f"표시 구간: {table.index[0]} ~ {table.index[-1]}")
    st.caption(
        f"최근 관측월 {months}개 요청 / 실제 {len(table)}개 월 표시 / "
        "단위: 억 달러 / 출처: 관세청 시군구별 수출"
    )

    chart = (
        alt.Chart(backend.exports_chart_long(imported["exports"], last_months=months))
        .transform_filter(alt.FieldOneOfPredicate(field="region", oneOf=regions))
        .mark_line(point=True)
        .encode(
            x=alt.X("ym:O", title="월"),
            y=alt.Y(
                "export_100m_usd:Q",
                title="수출 (억 달러)",
                axis=alt.Axis(format=",.1f"),
            ),
            color=alt.Color("region:N", title="지역"),
            tooltip=[
                alt.Tooltip("ym:O", title="월"),
                alt.Tooltip("region:N", title="지역"),
                alt.Tooltip(
                    "export_100m_usd:Q",
                    title="수출 (억 달러)",
                    format=",.2f",
                ),
            ],
        )
        .properties(height=380)
    )
    st.altair_chart(chart, use_container_width=True)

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
        st.info("예측을 실행하지 못해 브리프, 분기 집계, 예측 이력은 보여 줄 수 없습니다.")
    elif result["status"] == "ok":
        brief = result["brief"]
        with st.container(border=True):
            st.markdown(f"**{result['target_quarter']} 요약 브리프**")
            st.markdown(brief.replace("~", "\\~"))
            if brief.startswith("[MOCK]"):
                st.caption(
                    "[MOCK]은 USE_MOCK=true 상태라 정해진 문장 틀로 만든 예시 문장이라는 표시입니다. "
                    ".env에서 USE_MOCK=false로 바꾸면 실제 Claude가 쓴 문장이 나옵니다."
                )
            _show_llm_status(result.get("llm"))

    tab_clean, tab_quarter, tab_history, tab_raw = st.tabs(["정제된 수출 자료", "분기 집계", "예측 이력", "올린 원본 CSV"])
    
    with tab_clean:
        st.caption("이천시, 청주시 HS 854232 월별 수출입니다. 저장돼 있던 자료와 이번 업로드를 합친 전체입니다.")
        st.dataframe(backend.exports_display_table(upload["imported"]["exports"]), hide_index=True)
        
    with tab_quarter:
        if result is None:
            st.info("예측 결과가 없어 분기 집계를 보여 줄 수 없습니다.")
        else:
            st.caption("두 지역 수출이 모두 있는 달만 더한 분기 합계와, 그 분기의 평균 환율입니다.")
            st.dataframe(backend.quarterly_display_table(result["quarterly"]), hide_index=True)
            
    with tab_history:
        if result is None:
            st.info("예측 결과가 없어 예측 이력을 보여 줄 수 없습니다.")
        else:
            st.caption(f"{result['target_quarter']} 예측을 언제 어떻게 했는지 보여 줍니다. 같은 날 다시 실행하면 그날 값은 덮어씁니다.")
            st.dataframe(backend.history_display_table(result["history"]), hide_index=True)
            
    with tab_raw:
        st.caption("올린 CSV를 가공하지 않고 그대로 보여 줍니다. 다른 지역, 다른 품목 행도 들어 있습니다.")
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
        st.warning(f"{llm['llm_message']}\n\n(상태: {llm['llm_status']})")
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
# 실행 순서 (담당: 강민규). 각 구역 담당자는 이 아래를 고치지 않는다
# =============================================================================
upload = load_upload()
result = render_forecast(upload)
render_consensus(result)
render_exports(upload)
render_details(upload, result)
