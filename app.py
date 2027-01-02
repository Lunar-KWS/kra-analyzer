import io, pandas as pd
import streamlit as st
from datetime import datetime, timedelta
from time_converter import load_cached_baselines, build_converted_records
from rules import evaluate_race
import analyzer_core as ac
from track_visualizer import build_track_zoom_html
from race_animator import build_race_animation_html
from pro_api_loader import load_all_pro_data

import base64
st.set_page_config(page_title="Stallion 경마 분석기", page_icon="🏇", layout="wide")

try:
    with open("banner.png", "rb") as f:
        b64_img = base64.b64encode(f.read()).decode("utf-8")
    st.markdown(f"""
        <div style="display:flex; justify-content:center; align-items:center; width:100%; margin-bottom:14px;">
            <img src="data:image/png;base64,{b64_img}" style="width:100%; max-width:960px; height:auto; max-height:190px; object-fit:contain; border-radius:10px; box-shadow:0 2px 8px rgba(0,0,0,0.08);"/>
        </div>
    """, unsafe_allow_html=True)
except Exception:
    st.title("🏇 Stallion 경마 분석기")

@st.cache_data(ttl=3600, show_spinner=False)
def get_cached_1y_and_baselines(meet, meet_name):
    return load_cached_baselines(), ac.load_1y_history(meet, meet_name)

MEET_MAP = {"서울 (토/일)": "1", "제주 (금/토)": "2", "부경 (금/일)": "3", "영천": "4"}
TRACK_LIST = ["건조", "양호", "다습", "포화", "불량"]

col1, col2, col3 = st.columns(3)
with col1:
    meet_label = st.selectbox("경마장 선택", list(MEET_MAP.keys()))
    MEET = MEET_MAP[meet_label]
    MEET_NAME = meet_label.split()[0]
with col2:
    today = datetime.now()
    days_to_fri = (4 - today.weekday()) % 7
    sel_date = st.date_input("경주 날짜 선택", value=today + timedelta(days=days_to_fri))
    RC_DATE = sel_date.strftime("%Y%m%d")
with col3:
    TODAY_TRACK = st.selectbox("당일 주로 상태", TRACK_LIST, index=1)
def analyze_single_race(rc_no, ctx):
    MEET, MEET_NAME, RC_DATE, TODAY_TRACK = ctx["meet"], ctx["meet_name"], ctx["rc_date"], ctx["today_track"]
    entries, sec_map, hist_by_horse = ctx["entries"], ctx["sec_map"], ctx["hist_by_horse"]
    raw_hist_df, cached_dist, cached_tw = ctx["raw_hist_df"], ctx["cached_dist"], ctx["cached_tw"]
    trial_map, pro_data, actual_ord_map = ctx["trial_map"], ctx["pro_data"], ctx["actual_ord_map"]
    top5_jk, top5_tr, combo_pairs, high_div_jks = ctx["top5_jk"], ctx["top5_tr"], ctx["combo_pairs"], ctx["high_div_jks"]
    is_past_date, is_past_replay = ctx["is_past_date"], ctx["is_past_replay"]

    s1_off, g3_off, g1_off = (0.5, 0.7, 0.5) if MEET == "4" else (0.0, 0.0, 0.0)
    g3_max, g1_max = (62.0, 23.0) if MEET == "2" else (46.0, 18.0)

    targets = [
        x for x in entries
        if int(x.get("rcNo", 0)) == rc_no
        and not ac.is_scratched(x)
        and not any(k in str(x.get("ordBigo", "")) for k in ("취소", "제외"))
    ]
    if not targets:
        return None, None, None

    target_dist = int(targets[0].get("rcDist", 1200))
    conv_df = build_converted_records(raw_hist_df, target_dist=target_dist, min_samples=15, cached_dist_stats=cached_dist, cached_tw_stats=cached_tw)
    conv_records = conv_df.to_dict("records") if not conv_df.empty else []

    horses = []
    for h in targets:
        hr_no, hr_name = str(h.get("hrNo", "")).strip(), str(h.get("hrName", "")).strip()
        sec = sec_map.get(hr_name) or sec_map.get(hr_no.lstrip("0")) or {}
        db_g3, db_g1, db_s1 = float(sec.get("ARcTimeG3f", 0) or 0), float(sec.get("ARcTimeG1f", 0) or 0), float(sec.get("ARcTimeS1f", 0) or 0)
        avg_g3f = round(db_g3 + g3_off, 1) if (30.0 <= db_g3 <= g3_max) else 99.0
        avg_g1f = round(db_g1 + g1_off, 1) if (10.0 <= db_g1 <= g1_max) else 99.0
        avg_s1f = round(db_s1 + s1_off, 1) if (11.0 <= db_s1 <= 20.0) else 0.0

        raw_my_h = sorted(hist_by_horse.get(hr_name) or hist_by_horse.get(hr_no.lstrip("0")) or [], key=lambda x: str(x.get("rcDate", "")), reverse=True)
        if avg_g3f == 99.0 and raw_my_h:
            fb_g3 = [round(v + g3_off, 1) for v in [float(x.get("bu_3fGTime", 0) or x.get("jeG3fTime", 0) or x.get("jeG3fAccTime", 0) or x.get("je_3fGTime", 0) or x.get("seG3fAccTime", 0) or 0) for x in raw_my_h[:5]] if 30.0 <= v <= g3_max]
            if fb_g3: avg_g3f = round(sum(fb_g3)/len(fb_g3), 1)
        if avg_g1f == 99.0 and raw_my_h:
            fb_g1 = []
            for x in raw_my_h[:5]:
                rt_x, g1_acc_x = float(x.get("rcTime", 0) or 0), float(x.get("jeG1fAccTime", 0) or x.get("seG1fAccTime", 0) or 0)
                v = float(x.get("bu_1fGTime", 0) or x.get("jeG1fTime", 0) or x.get("je_1fGTime", 0) or 0)
                if v == 0 and rt_x > 0 and g1_acc_x > 0: v = round(rt_x - g1_acc_x, 1)
                if 10.0 <= v <= g1_max: fb_g1.append(round(v + g1_off, 1))
            if fb_g1: avg_g1f = round(sum(fb_g1)/len(fb_g1), 1)

        tr_rec = trial_map.get(hr_name) or trial_map.get(hr_no.lstrip("0")) or {}
        real_cnt_t = len(raw_my_h) if is_past_replay else ac.parse_int_safe(h.get("rcCntT", 0))
        is_0_rookie = (real_cnt_t == 0)
        if tr_rec:
            t_s1 = float(tr_rec.get("rcTimeS1f", 0) or 0)
            t_g3 = float(tr_rec.get("rcTimeG3f", 0) or 0)
            t_g1 = float(tr_rec.get("rcTimeG1f", 0) or 0)
            s1_cut = -0.3 if is_0_rookie else 0.0
            g3_cut = -0.35 if is_0_rookie else 0.0
            if avg_s1f == 0.0 and 11.0 <= t_s1 <= 20.0: avg_s1f = round(t_s1 + s1_off + s1_cut, 1)
            if avg_g3f == 99.0 and 30.0 <= t_g3 <= g3_max: avg_g3f = round(t_g3 + g3_off + g3_cut, 1)
            if avg_g1f == 99.0 and 10.0 <= t_g1 <= g1_max: avg_g1f = round(t_g1 + g1_off, 1)

            raw_rt = str(tr_rec.get("rcTime", "") or "").strip()
            rt_tr = (float(raw_rt.split(":")[0])*60 + float(raw_rt.split(":")[1])) if ":" in raw_rt else (float(raw_rt) if raw_rt.replace(".","").isdigit() else 0.0)
            if rt_tr >= 400: rt_tr = int(rt_tr // 1000) * 60 + (rt_tr % 1000) / 10.0
            tr_dist = int(tr_rec.get("rcDist", 1000) or 1000)
            if rt_tr > 30.0 and tr_dist >= 800:
                pace_100 = rt_tr / (tr_dist / 100.0)
                if avg_s1f == 0.0: avg_s1f = round(pace_100 * 2.15 + s1_off + s1_cut, 1)
                if avg_g3f == 99.0: avg_g3f = round(pace_100 * 6.15 + g3_off + g3_cut, 1)
                if avg_g1f == 99.0: avg_g1f = round(pace_100 * 2.12 + g1_off, 1)

        if is_0_rookie:
            if avg_s1f == 0.0: avg_s1f = 17.2 if MEET == "2" else round(13.8 + s1_off, 1)
            if avg_g3f == 99.0: avg_g3f = 50.4 if MEET == "2" else round(38.2 + g3_off, 1)
            if avg_g1f == 99.0: avg_g1f = 17.5 if MEET == "2" else round(13.3 + g1_off, 1)

        my_h = sorted([x for x in conv_records if (str(x.get("hrNo", "")).strip() == hr_no or str(x.get("hrName", "")).strip() == hr_name)], key=lambda x: str(x.get("rcDate", "")), reverse=True)
        p_hist = []
        for x in my_h[:10]:
            w_pct, rt = float(x.get("waterPercent", 5.0) or 5.0), float(x.get("rcTime_sec", 0) or 0)
            conv_t = float(x.get("converted_rcTime", 0) or 0) if pd.notna(x.get("converted_rcTime")) else 0.0
            spd_idx = float(x.get("speed_index", 0) or 0) if pd.notna(x.get("speed_index")) else None
            p_hist.append({"no": ac.parse_int_safe(x.get("chulNo", 0)), "rcDate": x.get("rcDate"), "dist": int(x.get("rcDist", 0) or 0), "track": x.get("track", ""), "wet": w_pct >= 10.0, "water_pct": w_pct, "ord": ac.parse_int_safe(x.get("ord", 99)), "rt": rt, "conv_t": conv_t, "spd_idx": spd_idx, "s1f_ord": ac.parse_int_safe(x.get("sjS1fOrd", 99)) or 99, "c3_ord": ac.parse_int_safe(x.get("sj_3cOrd", 99)) or 99, "c4_ord": ac.parse_int_safe(x.get("sj_4cOrd", 99)) or 99, "bigo": str(x.get("ordBigo", "") or "").strip(), "rank": str(x.get("rank", "") or "").strip(), "tool": str(x.get("hrTool", "") or "").strip(), "wg_val": ac.parse_wg_num(x.get("wgHr", "")), "budam": float(x.get("wgBudam", 0) or 0), "jk": x.get("jkName", ""), "rcName": x.get("rcName", "")})
        same_dist_rt = [x["rt"] for x in p_hist if x["dist"] == target_dist and 30.0 < x["rt"] < 200.0 and x["ord"] < 90]
        s1_ords = [x["s1f_ord"] for x in p_hist[:3] if x["s1f_ord"] < 99]
        is_front = (sum(s1_ords)/len(s1_ords) <= 5.0) if s1_ords else (avg_s1f <= (15.6 if MEET == "2" else 14.1) if avg_s1f > 0 else False)

        wg_str = str(h.get("wgHr", "") or "").strip()
        horses.append({"no": ac.parse_int_safe(h.get("chulNo", 0)), "name": hr_name, "age": ac.parse_int_safe(h.get("age", 9)) or 9, "jk": h.get("jkName", ""), "tr": h.get("trName", ""), "dist": target_dist, "budam": float(h.get("wgBudam", 0) or 0), "rank": str(h.get("rank", "") or "").strip(), "rating": ac.parse_int_safe(h.get("rating", 0)), "tool": str(h.get("hrTool", "") or "").strip(), "wg_hr": wg_str, "wg_val": ac.parse_wg_num(wg_str), "cnt_t": ac.parse_int_safe(h.get("rcCntT", 0)) if not is_past_replay else len(raw_my_h), "hist": p_hist, "is_front": is_front, "avg_s1f": avg_s1f, "avg_g3f": avg_g3f, "avg_g1f": avg_g1f, "dist_best": f"{min(same_dist_rt):.1f}초" if same_dist_rt else "-", "dist_avg": f"{sum(same_dist_rt)/len(same_dist_rt):.1f}초" if same_dist_rt else "-", "actual_ord": actual_ord_map.get((rc_no, hr_name), "-"), "train_days": pro_data["train_cnt"].get(hr_name, -1), "disease_info": pro_data["disease"].get(hr_name, "")})

    evaluate_race(horses, MEET, TODAY_TRACK, RC_DATE, top_jockeys=top5_jk, top_trainers=top5_tr, combo_pairs=combo_pairs, high_div_jockeys=high_div_jks)
    ranked = sorted(horses, key=lambda x: (-x["final_score"], x["no"]))

    valid_ests = [x.get("est_time", 999.0) for x in ranked[:6] if x.get("est_time", 999.0) < 900]
    spread_1_6 = (max(valid_ests) - min(valid_ests)) if len(valid_ests) >= 5 else 1.5
    gap_1_2 = (ranked[0]["final_score"] - ranked[1]["final_score"]) if len(ranked) >= 2 else 0.0
    gap_1_3 = (ranked[0]["final_score"] - ranked[2]["final_score"]) if len(ranked) >= 3 else 0.0
    est_gap_1_3 = (ranked[2].get("est_time", 999.0) - ranked[0].get("est_time", 999.0)) if len(ranked) >= 3 else 0.0

    if (gap_1_2 >= 6.0 and est_gap_1_3 >= 0.4) or (gap_1_3 >= 13.0 and est_gap_1_3 >= 0.5):
        r_type = "유력"
        r_badge = f"🎯 초강력 유력 경주 (1위 점수차 +{gap_1_2:.1f}점 / 기록우위 {est_gap_1_3:.2f}초)"
    elif spread_1_6 <= 1.1 and gap_1_3 < 8.0:
        r_type = "혼전"
        r_badge = f"🔥 혼전 경주 (1~6위 예상기록 {spread_1_6:.2f}초 이내 초박빙 접전)"
    else:
        r_type = "보통"
        r_badge = f"⚖️ 일반 경주 (1~6위 예상기록 편차 {spread_1_6:.2f}초)"

    rows = []
    for idx, h in enumerate(ranked, start=1):
        u_sc, u_rsn = h.get("upset_score", 0), h.get("upset_reason", "-")
        if idx <= 3:
            dh = f"주력({u_rsn})" if u_sc >= 20 else "주력"
        elif r_type == "유력" and (u_sc >= 15 or h.get("avg_g1f", 99) <= (15.5 if MEET == "2" else 13.0)):
            dh = f"🚨이변가능마({u_rsn})"
        elif u_sc >= 25:
            dh = f"🔥강력복병({u_rsn})"
        elif u_sc >= 15:
            dh = f"⚡주의복병({u_rsn})"
        else:
            dh = "-"
        r = {"예상순위": int(idx), "종합점수": round(float(h["final_score"]), 1), "복병지수": round(float(u_sc), 1)}
        if is_past_date: r["실제착순"] = h["actual_ord"]
        r.update({
            "마번": int(h["no"]),
            "마명": h["name"],
            "기수": h["jk"],
            "조교사": h["tr"],
            "부중": round(float(h["budam"]), 1),
            "각질": "선행/선입" if h["is_front"] else "추입/자유",
            "해당거리최고": h["dist_best"],
            "해당거리평균": h["dist_avg"],
            "평균S1F": round(float(h["adj_s1f"]), 1) if h["adj_s1f"] > 0 else "-",
            "평균G3F": round(float(h["avg_g3f"]), 1) if h["avg_g3f"] < 99 else "-",
            "평균G1F": round(float(h["avg_g1f"]), 1) if h["avg_g1f"] < 99 else "-",
            "채점상세": h["reason_str"],
            "복병구분": dh,
        })
        rows.append(r)


    sh_name = f"{rc_no}경주({target_dist}m)"
    return sh_name, (pd.DataFrame(rows), r_type, r_badge), horses

if st.button("🚀 전체 경주 분석 실행", type="primary", use_container_width=True):
    prog_bar = st.progress(0, text=f"⏳ [0%] [{MEET_NAME}] {RC_DATE} 출마표 조회 중...")
    is_past_date = (RC_DATE < datetime.now().strftime("%Y%m%d"))

    # 1단계 (15%): 출마표 최우선 조회
    entries = []
    for p in range(1, 4):
        c = ac.fetch("/B551015/API26_2/entrySheet_2", f"pageNo={p}&numOfRows=200&meet={MEET}&rc_date={RC_DATE}")
        if not c: break
        entries.extend([x for x in c if str(x.get("rcDate")) == RC_DATE])

    prog_bar.progress(15, text="⏳ [15%] 1년 롤링 경주 성적 DB 로딩 중...")
    (cached_dist, cached_tw), hist_all = get_cached_1y_and_baselines(MEET, MEET_NAME)

    is_past_replay = False
    if not entries:
        entries = [x for x in hist_all if str(x.get("rcDate")) == RC_DATE]
        if not entries and is_past_date:
            for res_ep in ("/B551015/API214_1/raceResult_1", "/B551015/API4_1/raceResult_1"):
                r_old = ac.fetch(res_ep, f"pageNo=1&numOfRows=300&meet={MEET}&rc_date={RC_DATE}")
                if r_old and isinstance(r_old, list):
                    entries = [x for x in r_old if str(x.get("rcDate")) == RC_DATE]
                    if entries:
                        break
        is_past_replay = bool(entries)


    if not entries:
        prog_bar.empty()
        st.error(f"⚠️ 한국마사회(KRA) 출마표 API 서버가 일시적으로 응답 지연(SERVICETIMEOUT) 상태입니다. 1~2분 뒤 다시 [전체 경주 분석 실행]을 눌러 주세요.")

        st.stop()

    # 2단계 (35%): 주행심사·훈련·질병 정보 수집
    prog_bar.progress(35, text="⏳ [35%] 주행심사·일별훈련·질병 이력 조회 중...")
    pro_data = load_all_pro_data(MEET, RC_DATE)
    trial_map = pro_data["trial"]

    actual_ord_map = {}
    if is_past_date:
        for x in hist_all:
            if str(x.get("rcDate")) == RC_DATE:
                o_val = ac.parse_int_safe(x.get("ord", 99))
                actual_ord_map[(ac.parse_int_safe(x.get("rcNo", 0)), str(x.get("hrName", "")).strip())] = f"{o_val}착" if o_val < 90 else "중지/제외"

    # 3단계 (50%): 당일 취소·제외 및 기수변경 반영
    prog_bar.progress(50, text="⏳ [50%] 당일 출전취소·제외 및 기수변경 반영 중...")
    if not is_past_replay:
        chg_list = []
        for chg_ep in ("/B551015/API26_2/entryChange_2", "/B551015/API43_1/raceChangeInfo_1"):
            res_c = ac.fetch(chg_ep, f"pageNo=1&numOfRows=300&meet={MEET}&rc_date={RC_DATE}")
            if res_c and isinstance(res_c, list):
                chg_list.extend(res_c)
                break
        for chg in chg_list:
            if not isinstance(chg, dict): continue
            c_rc = ac.parse_int_safe(chg.get("rcNo", 0))
            c_no = ac.parse_int_safe(chg.get("chulNo", 0))
            c_nm = str(chg.get("hrName", "")).strip()
            c_type = str(chg.get("chgItem", "") or chg.get("chgReason", "") or chg.get("status", "") or "").strip()
            after_val = str(chg.get("afterInfo", "") or chg.get("afterJkName", "") or chg.get("jkName", "") or "").strip()
            for ent in entries:
                if ac.parse_int_safe(ent.get("rcNo", 0)) == c_rc and ((c_no > 0 and ac.parse_int_safe(ent.get("chulNo", 0)) == c_no) or (c_nm and str(ent.get("hrName", "")).strip() == c_nm)):
                    if any(k in c_type for k in ("취소", "제외")):
                        ent["ordBigo"] = c_type
                    elif "기수" in c_type and after_val:
                        ent["jkName"] = after_val.split("(")[0].strip()
                        if chg.get("wgBudam"):
                            ent["wgBudam"] = chg.get("wgBudam")

    # 4단계 (65%): 구간별 평균 기록 및 기수·조교사 통계 산출
    prog_bar.progress(65, text="⏳ [65%] 구간 기록(S1F·G3F·G1F) 및 기수·조교사 통계 계산 중...")
    rc_nos = sorted(list(set(int(x.get("rcNo", 0)) for x in entries if int(x.get("rcNo", 0)) > 0)))
    sec_tasks = [("/B551015/API37_1/sectionRecord_1", f"pageNo={p}&numOfRows=100&meet={MEET}&rc_date={RC_DATE}") for p in range(1, 6)]
    sec_all = ac.fetch_many(sec_tasks, max_workers=5)

    sec_map = {str(x.get("hrName", "")).strip(): x for x in sec_all if x.get("hrName")}
    for x in sec_all:
        if x.get("hrNo"): sec_map[str(x.get("hrNo")).strip().lstrip("0")] = x

    hist_by_horse = {}
    for x in hist_all:
        if str(x.get("rcDate", "")) < RC_DATE:
            nm, hno = str(x.get("hrName", "")).strip(), str(x.get("hrNo", "")).strip().lstrip("0")
            if nm: hist_by_horse.setdefault(nm, []).append(x)
            if hno: hist_by_horse.setdefault(hno, []).append(x)

    raw_hist_df = pd.DataFrame(hist_all)
    if not raw_hist_df.empty:
        raw_hist_df["meet"] = MEET_NAME
        raw_hist_df = raw_hist_df[raw_hist_df["rcDate"].astype(str) < RC_DATE]

    ctx = {
        "meet": MEET, "meet_name": MEET_NAME, "rc_date": RC_DATE, "today_track": TODAY_TRACK,
        "entries": entries, "sec_map": sec_map, "hist_by_horse": hist_by_horse,
        "raw_hist_df": raw_hist_df, "cached_dist": cached_dist, "cached_tw": cached_tw,
        "trial_map": trial_map, "pro_data": pro_data, "actual_ord_map": actual_ord_map,
        "top5_jk": ac.get_top5_people_2m(raw_hist_df, RC_DATE, "jkName", "기수", min_cnt=10),
        "top5_tr": ac.get_top5_people_2m(raw_hist_df, RC_DATE, "trName", "조교사", min_cnt=10),
        "combo_pairs": ac.get_combo_pairs(raw_hist_df, RC_DATE),
        "high_div_jks": ac.get_high_div_jockeys(raw_hist_df, RC_DATE),
        "is_past_date": is_past_date, "is_past_replay": is_past_replay,
    }

    # 5단계 (70% ~ 98%): 경주별 순위·복병·트랙 전개 시뮬레이션
    race_tables, race_horses = {}, {}
    total_rc = max(1, len(rc_nos))
    for i, rc_no in enumerate(rc_nos, start=1):
        pct = 70 + int((i / total_rc) * 28)
        prog_bar.progress(pct, text=f"⏳ [{pct}%] {rc_no}경주 / 총 {total_rc}경주 분석 및 전개도 생성 중...")
        sh_name, tbl_pack, h_list = analyze_single_race(rc_no, ctx)
        if sh_name:
            race_tables[sh_name] = tbl_pack
            race_horses[sh_name] = h_list

    prog_bar.progress(100, text="✅ [100%] 전체 경주 분석 완료!")
    prog_bar.empty()
    st.session_state["kra_ctx"] = ctx
    st.session_state["race_tables"] = race_tables
    st.session_state["race_horses"] = race_horses

def rerun_single_race_cb(rc_num):
    ctx = st.session_state.get("kra_ctx")
    if not ctx:
        return
    new_ent = []
    for p in range(1, 4):
        c = ac.fetch("/B551015/API26_2/entrySheet_2", f"pageNo={p}&numOfRows=200&meet={ctx['meet']}&rc_date={ctx['rc_date']}")
        if not c:
            break
        new_ent.extend([x for x in c if str(x.get("rcDate")) == ctx["rc_date"] and int(x.get("rcNo", 0)) == rc_num])
    if new_ent:
        ctx["entries"] = [x for x in ctx["entries"] if int(x.get("rcNo", 0)) != rc_num] + new_ent

    for chg_ep in ("/B551015/API26_2/entryChange_2", "/B551015/API43_1/raceChangeInfo_1"):
        res_c = ac.fetch(chg_ep, f"pageNo=1&numOfRows=300&meet={ctx['meet']}&rc_date={ctx['rc_date']}")
        if res_c and isinstance(res_c, list):
            for chg in res_c:
                if isinstance(chg, dict) and ac.parse_int_safe(chg.get("rcNo", 0)) == rc_num:
                    c_no = ac.parse_int_safe(chg.get("chulNo", 0))
                    c_nm = str(chg.get("hrName", "")).strip()
                    c_type = str(chg.get("chgItem", "") or chg.get("chgReason", "") or chg.get("status", "") or "").strip()
                    after_val = str(chg.get("afterInfo", "") or chg.get("afterJkName", "") or chg.get("jkName", "") or "").strip()
                    for ent in ctx["entries"]:
                        if int(ent.get("rcNo", 0)) == rc_num and ((c_no > 0 and ac.parse_int_safe(ent.get("chulNo", 0)) == c_no) or (c_nm and str(ent.get("hrName", "")).strip() == c_nm)):
                            if any(k in c_type for k in ("취소", "제외")):
                                ent["ordBigo"] = c_type
                            elif "기수" in c_type and after_val:
                                ent["jkName"] = after_val.split("(")[0].strip()
                                if chg.get("wgBudam"):
                                    ent["wgBudam"] = chg.get("wgBudam")
            break

    new_sh, new_pack, new_h = analyze_single_race(rc_num, ctx)
    if new_sh:
        st.session_state["kra_ctx"] = ctx
        st.session_state["race_tables"][new_sh] = new_pack
        st.session_state["race_horses"][new_sh] = new_h
        st.session_state["reanalyzed_msg"] = f"✅ {rc_num}경주 최신 데이터(기수변경·취소/제외) 반영 완료!"

if "race_tables" in st.session_state and st.session_state["race_tables"]:
    ctx = st.session_state["kra_ctx"]
    race_tables = st.session_state["race_tables"]
    race_horses = st.session_state["race_horses"]

    if st.session_state.get("reanalyzed_msg"):
        st.toast(st.session_state.pop("reanalyzed_msg"), icon="🔄")

    excel_buf = io.BytesIO()
    with pd.ExcelWriter(excel_buf, engine="openpyxl") as writer:
        for sh_name, (df_r, _, _) in race_tables.items():
            df_r.to_excel(writer, sheet_name=sh_name, index=False)

    st.success(f"✅ [{ctx['meet_name']}] {ctx['rc_date']} 전체 {len(race_tables)}개 경주 분석 완료!")
    st.download_button("📥 분석결과 엑셀 다운로드", data=excel_buf.getvalue(), file_name=f"{ctx['meet_name']}_분석_{ctx['rc_date']}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def highlight_upset_row(row):
        if "🚨이변가능마" in str(row.get("복병구분", "")):
            return ["color: #D32F2F; font-weight: bold; background-color: #FFF5F5"] * len(row)
        return [""] * len(row)

    sh_keys = list(race_tables.keys())
    sel_sh = st.radio(
        "경주 선택",
        sh_keys,
        format_func=lambda k: f"{k} [{race_tables[k][1]}]",
        horizontal=True,
        key="selected_race_tab",
        label_visibility="collapsed"
    )

    df_t, r_type, r_badge = race_tables[sel_sh]
    cur_horses = race_horses[sel_sh]
    rc_num = int(sel_sh.split("경주")[0])

    c_top1, c_top2 = st.columns([3, 1])
    with c_top1:
        if r_type == "유력":
            st.success(r_badge)
        elif r_type == "혼전":
            st.error(r_badge)
        else:
            st.info(r_badge)
    with c_top2:
        st.button(
            f"🔄 {rc_num}경주만 재분석",
            key=f"re_{rc_num}",
            use_container_width=True,
            on_click=rerun_single_race_cb,
            args=(rc_num,),
            help="기수변경·출전취소·제외 발생 시 이 경주만 1초 만에 재계산합니다"
        )

    num_cols = [c for c in ("종합점수", "복병지수", "부중", "평균S1F", "평균G3F", "평균G1F") if c in df_t.columns]
    styler = df_t.style.apply(highlight_upset_row, axis=1).format(
        {c: (lambda v: f"{v:.1f}" if isinstance(v, (int, float)) else v) for c in num_cols}
    )
    st.dataframe(styler, use_container_width=True, hide_index=True)
    st.caption("🏇 경주 구간별 전개 예상도 (상단: 3코너 / 하단: G1F 전방 200m ➔ Goal)")
    st.components.v1.html(build_track_zoom_html(cur_horses, meet=ctx["meet"]), height=230, scrolling=False)
    st.caption("🎬 50m 구간별 경주 전개 시뮬레이션 애니메이션 (출발 ➔ 결승선)")
    st.components.v1.html(build_race_animation_html(cur_horses, meet=ctx["meet"], target_dist=int(sel_sh.split("(")[1].replace("m)", "")), rc_no=rc_num), height=435, scrolling=False)
