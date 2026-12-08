import json

import folium
from folium.plugins import LocateControl, PolyLineTextPath
try:                                    # 현재 위치 버튼용 (설치 안 돼 있으면 버튼만 숨김)
    from streamlit_js_eval import get_geolocation
except ImportError:
    get_geolocation = None
import lightgbm as lgb
import streamlit as st
from streamlit_folium import st_folium

import streamlit.components.v1 as components

import core
import nav

st.set_page_config(page_title="칼로리 맞춤 러닝 코스", page_icon="🏃", layout="wide")

DEFAULT_START = (35.1760, 126.9058)          # 시작 지도 위치 (광주)
COLORS = ["#2a78d6", "#eb6834", "#1baf7a"]   # 코스 A, B, C
NAMES = ["A", "B", "C"]


@st.cache_resource
def load():
    model = lgb.Booster(model_file="hr_model.txt")
    with open("app_defaults.json", encoding="utf-8") as f:
        defaults = json.load(f)
    return model, defaults


def get_api_key():
    try:
        return st.secrets["ORS_API_KEY"]
    except Exception:  # noqa: BLE001 - Secrets가 없으면 화면에서 입력
        return st.sidebar.text_input("OpenRouteService API 키", type="password")


def pace_input(label, default, key):
    """분/초로 페이스 입력 → 분/km (소수)"""
    st.markdown(f"**{label}**")
    c1, c2 = st.columns(2)
    m = c1.number_input("분", 3, 12, int(default), key=f"{key}_m")
    s0 = min(55, int(round((default - int(default)) * 60 / 5) * 5))
    s = c2.number_input("초", 0, 55, s0, step=5, key=f"{key}_s")
    return m + s / 60


model, defaults = load()
if "start" not in st.session_state:
    st.session_state.start = DEFAULT_START
if "results" not in st.session_state:
    st.session_state.results = None
if "search_error" not in st.session_state:
    st.session_state.search_error = None

# ------------------------------------------------------------------ 사이드바: 입력
with st.sidebar:
    st.header("🎯 목표")
    target = st.number_input("목표 소모 칼로리 (kcal)", 50, 1500, 300, step=10)
    pace = pace_input("목표 페이스 (분/km)", 6.0, "pace")

    st.header("🙋 내 정보")
    gender = st.radio("성별", ["남성", "여성"], horizontal=True)
    male = gender == "남성"
    gkey = "male" if male else "female"
    age = st.number_input("나이", 10, 90, 25)
    weight = st.number_input("몸무게 (kg)", 30, 200, 65)

    st.header("📈 최근 러닝 기록")
    pace_recent = pace_input("최근 평소 페이스 (분/km)", float(defaults["pace_recent_median"][gkey]), "prec")
    know_hr = st.checkbox("최근 러닝 평균 심박을 알아요 (스마트워치 등)", value=True)
    if know_hr:
        hr_recent = st.number_input("최근 러닝 평균 심박 (bpm)", 80, 200, int(defaults["hr_recent_median"][gkey]))
        hr_error = defaults["hr_error_known"]
    else:
        hr_recent = float(defaults["hr_recent_median"][gkey])
        hr_error = defaults["hr_error_unknown"]
        st.caption(f"성별 평균({hr_recent:.0f}bpm)으로 추정해요. 입력하면 예측 범위가 ±{defaults['hr_error_unknown']} → "
                   f"±{defaults['hr_error_known']}bpm으로 좁아져요.")
    api_key = get_api_key()

user = dict(male=male, weight=weight, age=age, hr_recent=hr_recent, pace_recent=pace_recent, hr_error=hr_error)

# ------------------------------------------------------------------ 안내 화면 (내비게이션)
if st.session_state.get("nav") and st.session_state.results:
    res = st.session_state.results
    sel = min(st.session_state.get("sel", 0), len(res) - 1)
    r = res[sel]
    # 내비게이션만 화면 전체에 꽉 차게: Streamlit 제목·사이드바·여백을 숨기고 지도 화면을 고정
    st.markdown("""<style>
      header[data-testid="stHeader"], section[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
      [data-testid="collapsedControl"], [data-testid="stToolbar"], [data-testid="stDecoration"], footer,
      [class*="viewerBadge"] { display:none !important; }
      html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] { overflow:hidden !important; }
      iframe { position:fixed !important; inset:0 !important; width:100vw !important; height:100vh !important;
               height:100dvh !important; border:0 !important; z-index:999990 !important; }
      div.stButton { position:fixed !important; top:12px; left:10px; z-index:999999 !important; width:auto !important; }
      div.stButton button { padding:6px 12px !important; min-height:0 !important; border-radius:12px !important;
                            background:rgba(0,0,0,.55) !important; color:#fff !important; border:1px solid #777 !important; }
    </style>""", unsafe_allow_html=True)
    if st.button("✕ 종료"):
        st.session_state.nav = False
        st.rerun()
    components.html(nav.build_html(r, core.turn_list(r), user, pace, COLORS[sel],
                                   demo=st.session_state.get("demo", False)), height=720)
    st.stop()

# ------------------------------------------------------------------ 본문
st.title("🏃 칼로리 맞춤 러닝 코스")
st.markdown("목표 칼로리와 페이스를 정하고, **지도에서 출발 위치를 클릭**한 뒤 **코스 찾기**를 누르세요. "
         "출발점으로 돌아오는 코스 중 목표 칼로리에 가장 가까운 코스를 추천해요.")

left, right = st.columns([3, 2])
with left:
    lat, lon = st.session_state.start
    m = folium.Map(location=[lat, lon], zoom_start=14, tiles="OpenStreetMap")
    folium.Marker([lat, lon], tooltip="출발·도착", icon=folium.Icon(color="red", icon="play")).add_to(m)
    LocateControl(strings={"title": "내 위치 보기"}, flyTo=True).add_to(m)
    res = st.session_state.results
    if res:
        sel = min(st.session_state.get("sel", 0), len(res) - 1)
        # 선택 안 한 코스: 얇고 반투명하게 먼저 그리기
        for i, r in enumerate(res):
            if i != sel:
                folium.PolyLine([(c[1], c[0]) for c in r["coords"]], color=COLORS[i], weight=3, opacity=0.25,
                                tooltip=f"코스 {NAMES[i]}").add_to(m)
        # 선택한 코스: 진하게 + 방향 화살표 + 1km 표시 + 출발점과 점선 연결
        r = res[sel]
        pts = [(c[1], c[0]) for c in r["coords"]]
        line = folium.PolyLine(pts, color=COLORS[sel], weight=6, opacity=0.95,
                               tooltip=f"코스 {NAMES[sel]}: {r['dist_km']:.1f}km · 약 {r['kcal']:.0f}kcal")
        line.add_to(m)
        # 방향 화살표: 코스 선 위에 흰색 + 검은 테두리로 (선 색과 구분되게)
        PolyLineTextPath(line, "      ►      ", repeat=True, offset=5,
                         attributes={"fill": "#ffffff", "stroke": "#1f1f1e", "stroke-width": "0.8",
                                     "font-weight": "bold", "font-size": "15"}).add_to(m)
        for a in (pts[0], pts[-1]):
            folium.PolyLine([(lat, lon), a], color=COLORS[sel], weight=3, opacity=0.9, dash_array="6,8").add_to(m)
        for km, la, lo in core.km_marks(r["coords"]):
            folium.Marker([la, lo], icon=folium.DivIcon(
                html=f"<div style='background:white;border:2px solid {COLORS[sel]};border-radius:50%;width:22px;"
                     f"height:22px;line-height:18px;text-align:center;font-size:11px;font-weight:bold;"
                     f"color:#222;transform:translate(-11px,-11px)'>{km}</div>"),
                tooltip=f"{km}km 지점").add_to(m)
        m.fit_bounds([[min(p[0] for p in pts), min(p[1] for p in pts)],
                      [max(p[0] for p in pts), max(p[1] for p in pts)]], padding=(20, 20))
    out = st_folium(m, height=520, use_container_width=True, returned_objects=["last_clicked"], key="map")
    if out and out.get("last_clicked"):
        new = (out["last_clicked"]["lat"], out["last_clicked"]["lng"])
        if new != st.session_state.start:
            st.session_state.start = new
            st.session_state.results = None
            st.session_state.search_error = None
            st.rerun()

with right:
    st.subheader("출발 위치")
    st.caption(f"위도 {lat:.5f}, 경도 {lon:.5f} · 지도를 클릭하면 바뀌어요")
    if get_geolocation is not None:
        if st.button("📍 현재 위치에서 출발"):
            st.session_state.want_loc = True
        if st.session_state.get("want_loc"):
            loc = get_geolocation()
            if isinstance(loc, dict) and "coords" in loc:
                st.session_state.start = (loc["coords"]["latitude"], loc["coords"]["longitude"])
                st.session_state.results = None
                st.session_state.search_error = None
                st.session_state.want_loc = False
                st.rerun()
            elif isinstance(loc, dict) and "error" in loc:
                st.session_state.want_loc = False
                st.warning("위치를 가져오지 못했어요. 브라우저에서 위치 권한을 허용하거나 지도를 직접 클릭해주세요.")
            else:
                st.caption("위치를 확인하는 중... 브라우저가 위치 권한을 물으면 '허용'을 눌러주세요.")
    st.markdown(f"목표 **{target}kcal** · 페이스 **{core.fmt_pace(pace)}/km** "
                f"(평소보다 {'빠르게' if pace < pace_recent else '느리게' if pace > pace_recent else '같게'})")

    if st.button("🔎 코스 찾기", type="primary"):
        if not api_key:
            st.session_state.search_error = None
            st.error("OpenRouteService API 키가 필요해요. 사이드바에 입력하거나 Secrets에 설정하세요.")
        else:
            with st.spinner("코스를 만들고 칼로리를 계산하는 중... (10~20초)"):
                found, errors = core.find_courses(model, api_key, lat, lon, target, pace, user)
            st.session_state.results = found
            st.session_state.sel = 0
            st.session_state.search_error = None if found else (errors[0] if errors else "")
            st.rerun()

    if st.session_state.get("search_error") is not None:
        st.error("코스를 만들지 못했어요. 출발 위치를 큰길이나 공원 근처로 바꿔보세요.")
        if st.session_state.search_error:
            st.caption(st.session_state.search_error)

    res = st.session_state.results
    if res:
        st.radio("지도에 표시할 코스", list(range(len(res))), key="sel", horizontal=True,
                 format_func=lambda i: f"코스 {NAMES[i]} · {res[i]['kcal']:.0f}kcal")
        st.caption("선택한 코스는 진하게, 화살표(►)는 달리는 방향, 흰 동그라미 숫자는 km 지점이에요.")
        sel = min(st.session_state.get("sel", 0), len(res) - 1)
        c1, c2 = st.columns([1, 1])
        if c1.button(f"🧭 코스 {NAMES[sel]} 안내 시작", type="primary"):
            st.session_state.nav = True
            st.rerun()
        c2.checkbox("🎬 시연 모드 (가상 주행)", key="demo",
                    help="GPS 대신 가상 러너가 목표 페이스로 코스를 10배속으로 달려요. 발표·테스트용이에요.")
        turns = core.turn_list(res[sel])
        with st.expander(f"갈림길 미리 보기 ({len(turns)}곳)"):
            st.markdown("**0.0km** 출발")
            for no, km, msg, _, _, _ in turns:
                st.markdown(f"**{no}.** {km:.1f}km 지점 — {msg}")
            st.markdown(f"**{res[sel]['dist_km']:.1f}km** 출발점 도착 🏁")
        for i, r in enumerate(res):
            with st.container(border=True):
                best = "  ·  목표에 가장 가까워요" if i == 0 else ""
                st.markdown(f"<span style='color:{COLORS[i]};font-size:1.3em'>●</span> "
                            f"**코스 {NAMES[i]}**{best}", unsafe_allow_html=True)
                c1, c2, c3 = st.columns(3)
                c1.metric("예상 칼로리", f"{r['kcal']:.0f} kcal")
                c2.metric("거리", f"{r['dist_km']:.1f} km")
                c3.metric("시간", f"{r['minutes']:.0f} 분")
                for t in r.get("tags", []):
                    st.markdown(f"- {t}")
                st.caption(f"칼로리 범위 {r['kcal_lo']:.0f}–{r['kcal_hi']:.0f}kcal · "
                           f"예상 평균 심박 {r['hr']:.0f}bpm ({r['hr_lo']:.0f}–{r['hr_hi']:.0f}) · "
                           f"오르막 합계 {r['ascent_m']:.0f}m")

st.divider()
st.caption("예측 모델: LightGBM · 학습 데이터 UCSD FitRec(Endomondo) 러닝 기록 약 6.6만 건, 사용자 683명 · "
           "처음 보는 사용자 기준 평균 심박 오차 5.3bpm, 90%가 ±12bpm 이내 · 칼로리는 Keytel(2005) 공식으로 계산 · "
           "코스: OpenRouteService · 건강 상태에 따라 실제와 다를 수 있으니 참고용으로 사용하세요.")
