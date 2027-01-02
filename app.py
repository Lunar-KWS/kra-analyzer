import io, base64, pandas as pd
import streamlit as st
from datetime import datetime, timedelta
from time_converter import load_cached_baselines, build_converted_records
from rules import evaluate_race
import analyzer_core as ac
from track_visualizer import build_track_zoom_html
from race_animator import build_race_animation_html
import kra_rpt_parser as kp
from track_speed_table import adjust_by_speed_table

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

kp.ensure_initial_db()
tb_hist, tb_trial, tb_train, tb_ent, _, _ = kp.load_local_dbs("1")
jj_hist, jj_trial, jj_train, jj_ent, _, _ = kp.load_local_dbs("2")


if st.session_state.get("db_saved_banner"):
    st.success(st.session_state.pop("db_saved_banner"))

with st.expander("📂 KRA 공식 RPT / TXT 자료 업로드 (서울 · 영남 · 제주 경마장별 분리 업로드)", expanded=True):
    st.info(
        f"🐎 **더러브렛 통합 DB(서울+영남):** 성적 {len(tb_hist):,}건 · 출전표 {len(tb_ent):,}두 · 주행심사 {len(tb_trial):,}두 · 조교 {len(tb_train):,}두\n\n"
        f"🐴 **제주(조랑말) 독립 DB:** 성적 {len(jj_hist):,}건 · 출전표 {len(jj_ent):,}두 · 주행심사 {len(jj_trial):,}두 · 조교 {len(jj_train):,}두"
    )

    REGION_OPTIONS = {
        "🟦 서울 경마 업로드": ("seoul", "서울"),
        "🟩 영남 경마(부경·영천) 업로드": ("yeongnam", "영남(부경·영천)"),
        "🟧 제주 경마(조랑말) 업로드": ("jeju", "제주"),
    }
    sel_region_tab = st.radio(
        "업로드 대상 경마장 선택",
        list(REGION_OPTIONS.keys()),
        horizontal=True,
        key="upload_region_radio",
        label_visibility="collapsed",
    )
    r_key, r_label = REGION_OPTIONS[sel_region_tab]

    ver = st.session_state.get(f"up_ver_{r_key}", 0)
    files_r = st.file_uploader(
        f"{r_label} RPT / TXT 파일 다중 선택 (dacom01, 11, 23, 55, 71, 13)",
        type=["rpt", "txt"],
        accept_multiple_files=True,
        key=f"up_{r_key}_{ver}",
    )
    if files_r:
        if st.button(f"💾 선택한 {r_label} 파일 {len(files_r)}개 DB에 저장", key=f"btn_save_{r_key}_{ver}", type="primary"):
            pack = kp.save_region_files_to_db(files_r, r_key)
            today_s = datetime.now().strftime("%Y%m%d")
            recent_ents = [x for x in pack["entries"] if str(x.get("rcDate", "")) >= today_s]
            if recent_ents:
                st.session_state["cur_entries"] = recent_ents
            elif pack["entries"]:
                st.session_state["cur_entries"] = pack["entries"]

            st.session_state[f"up_ver_{r_key}"] = ver + 1
            st.session_state["db_saved_banner"] = f"✅ [{r_label}] DB 저장이 완료되었습니다! (총 {len(files_r)}개 파일 영구 저장 완료)"
            st.rerun()


    st.divider()
    c_bak1, c_bak2 = st.columns([1, 1])
    with c_bak1:
        st.download_button(
            "📦 전체 누적 DB 백업 다운로드 (kra_db.zip)",
            data=kp.export_db_zip_bytes(),
            file_name="kra_db.zip",
            mime="application/zip",
            use_container_width=True,
            help="PC에서 구축한 최신 DB를 ZIP 1개로 받아 GitHub에 올리거나 태블릿에서 바로 복원할 수 있습니다."
        )
    with c_bak2:
        zip_up = st.file_uploader("📥 백업 DB(kra_db.zip) 원클릭 복원", type=["zip"], key="zip_db_restore", label_visibility="collapsed")
        if zip_up is not None:
            if st.button("🔄 선택한 kra_db.zip 즉시 복원", key="btn_zip_restore", use_container_width=True):
                if kp.import_db_zip_bytes(zip_up.getvalue()):
                    st.session_state["db_saved_banner"] = "✅ 백업 DB(kra_db.zip) 복원이 완료되었습니다!"
                    st.rerun()

MEET_MAP = {"서울 (토/일)": "1", "제주 (금/토)": "2", "부경 (금/일)": "3", "영천": "4"}

TRACK_LIST = ["건조", "양호", "다습", "포화", "불량"]

# 업로드된 출전표가 있으면 경마장과 날짜를 자동 감지해 기본값으로 세팅
cur_entries = st.session_state.get("cur_entries", [])
auto_meet_idx, auto_date = 0, datetime.now()
if cur_entries:
    m0 = str(cur_entries[0].get("meet", "1"))
    auto_meet_idx = {"1": 0, "2": 1, "3": 2, "4": 3}.get(m0, 0)
    d0 = str(cur_entries[0].get("rcDate", ""))
    if len(d0) == 8:
        try:
            auto_date = datetime.strptime(d0, "%Y%m%d")
        except Exception:
            pass
elif auto_date.weekday() not in (4, 5, 6):
    auto_date = auto_date + timedelta(days=(4 - auto_date.weekday()) % 7)

col1, col2, col3 = st.columns(3)
with col1:
    meet_label = st.selectbox("경마장 선택", list(MEET_MAP.keys()), index=auto_meet_idx)
    MEET = MEET_MAP[meet_label]
    MEET_NAME = meet_label.split()[0]
with col2:
    sel_date = st.date_input("경주 날짜 선택", value=auto_date)
    RC_DATE = sel_date.strftime("%Y%m%d")
with col3:
    TODAY_TRACK = st.selectbox("당일 주로 상태", TRACK_LIST, index=1)

def analyze_single_race(rc_no, ctx):
    MEET, MEET_NAME, RC_DATE, TODAY_TRACK = ctx["meet"], ctx["meet_name"], ctx["rc_date"], ctx["today_track"]
    entries, hist_by_horse = ctx["entries"], ctx["hist_by_horse"]
    raw_hist_df, cached_dist, cached_tw = ctx["raw_hist_df"], ctx["cached_dist"], ctx["cached_tw"]
    trial_map, train_db, gear_dis = ctx["trial_map"], ctx["train_db"], ctx["gear_dis"]
    changes, actual_ord_map = ctx["changes"], ctx["actual_ord_map"]
    top5_jk, top5_tr, combo_pairs, high_div_jks = ctx["top5_jk"], ctx["top5_tr"], ctx["combo_pairs"], ctx["high_div_jks"]
    is_past_date, is_past_replay = ctx["is_past_date"], ctx["is_past_replay"]

    s1_off, g3_off, g1_off = (0.5, 0.7, 0.5) if MEET == "4" else (0.0, 0.0, 0.0)
    g3_max, g1_max = (62.0, 23.0) if MEET == "2" else (46.0, 18.0)

    cancel_set = changes.get("cancel", set())
    manual_excl = set(ctx.get("manual_exclude", {}).get(rc_no, []))
    jk_chg_map = changes.get("jk_change", {})
    budam_chg_map = changes.get("budam", {})
    wg_chg_map = changes.get("weight", {})

    targets = []
    for x in entries:
        if int(x.get("rcNo", 0)) != rc_no:
            continue
        no_x = ac.parse_int_safe(x.get("chulNo", 0))
        nm_x = str(x.get("hrName", "")).strip()
        if no_x in manual_excl or (rc_no, no_x) in cancel_set or (rc_no, nm_x) in cancel_set:
            continue

        if ac.is_scratched(x):
            continue
        ent_copy = dict(x)
        if (rc_no, no_x) in jk_chg_map:
            ent_copy["jkName"] = jk_chg_map[(rc_no, no_x)]
        if (rc_no, no_x) in budam_chg_map:
            ent_copy["wgBudam"] = budam_chg_map[(rc_no, no_x)]

        if (rc_no, no_x) in wg_chg_map:
            ent_copy["wgHr"] = wg_chg_map[(rc_no, no_x)]
        targets.append(ent_copy)

    if not targets:
        return None, None, None

    target_dist = int(targets[0].get("rcDist", 1200))
    conv_df = build_converted_records(raw_hist_df, target_dist=target_dist, min_samples=15, cached_dist_stats=cached_dist, cached_tw_stats=cached_tw)
    conv_records = conv_df.to_dict("records") if not conv_df.empty else []

    rc_dt = datetime.strptime(RC_DATE, "%Y%m%d")
    cut_14d = (rc_dt - timedelta(days=14)).strftime("%Y%m%d")

    horses = []
    for h in targets:
        hr_name = str(h.get("hrName", "")).strip()
        raw_my_h = sorted(hist_by_horse.get(hr_name, []), key=lambda x: str(x.get("rcDate", "")), reverse=True)

        # 과거 5전 성적표(dacom11)에서 조견표 기준으로 환산된 S1F, G3F, G1F 산출
        s1_vals, g3_vals, g1_vals = [], [], []
        for x in raw_my_h[:5]:
            rt_x = float(x.get("rcTime", 0) or 0)
            s1_x = float(x.get("ARcTimeS1f", 0) or 0)
            g3_x = float(x.get("bu_3fGTime", 0) or 0)
            g1_x = float(x.get("bu_1fGTime", 0) or 0)
            _, c_s1, c_g3, c_g1 = adjust_by_speed_table(
                x.get("meet", MEET_NAME), x.get("rank", ""), int(x.get("rcDist", 0) or 0), rt_x, s1_x, g3_x, g1_x
            )
            if 11.0 <= c_s1 <= 20.0: s1_vals.append(round(c_s1 + s1_off, 1))
            if 30.0 <= c_g3 <= g3_max: g3_vals.append(round(c_g3 + g3_off, 1))
            if 10.0 <= c_g1 <= g1_max: g1_vals.append(round(c_g1 + g1_off, 1))

        avg_s1f = round(sum(s1_vals) / len(s1_vals), 1) if s1_vals else 0.0
        avg_g3f = round(sum(g3_vals) / len(g3_vals), 1) if g3_vals else 99.0
        avg_g1f = round(sum(g1_vals) / len(g1_vals), 1) if g1_vals else 99.0


        tr_rec = trial_map.get(hr_name, {})
        real_cnt_t = len(raw_my_h) if is_past_replay else max(len(raw_my_h), ac.parse_int_safe(h.get("rcCntT", 0)))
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

            rt_tr = float(tr_rec.get("rcTime", 0) or 0)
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

        my_h = sorted([x for x in conv_records if str(x.get("hrName", "")).strip() == hr_name], key=lambda x: str(x.get("rcDate", "")), reverse=True)
        p_hist = []
        for x in my_h[:10]:
            w_pct, rt = float(x.get("waterPercent", 5.0) or 5.0), float(x.get("rcTime_sec", 0) or 0)
            conv_t = float(x.get("converted_rcTime", 0) or 0) if pd.notna(x.get("converted_rcTime")) else 0.0
            spd_idx = float(x.get("speed_index", 0) or 0) if pd.notna(x.get("speed_index")) else None
            p_hist.append({"no": ac.parse_int_safe(x.get("chulNo", 0)), "rcDate": x.get("rcDate"), "dist": int(x.get("rcDist", 0) or 0), "track": x.get("track", ""), "wet": w_pct >= 10.0, "water_pct": w_pct, "ord": ac.parse_int_safe(x.get("ord", 99)), "rt": rt, "conv_t": conv_t, "spd_idx": spd_idx, "spd_diff": float(x.get("track_speed_diff", 0.0) or 0.0), "s1f_ord": ac.parse_int_safe(x.get("sjS1fOrd", 99)) or 99, "c3_ord": ac.parse_int_safe(x.get("sj_3cOrd", 99)) or 99, "c4_ord": ac.parse_int_safe(x.get("sj_4cOrd", 99)) or 99, "bigo": str(x.get("ordBigo", "") or "").strip(), "rank": str(x.get("rank", "") or "").strip(), "tool": str(x.get("hrTool", "") or "").strip(), "wg_val": ac.parse_wg_num(x.get("wgHr", "")), "budam": float(x.get("wgBudam", 0) or 0), "jk": x.get("jkName", ""), "rcName": x.get("rcName", "")})


        same_dist_rt = [x["rt"] for x in p_hist if x["dist"] == target_dist and 30.0 < x["rt"] < 200.0 and x["ord"] < 90]
        s1_ords = [x["s1f_ord"] for x in p_hist[:3] if x["s1f_ord"] < 99]
        is_front = (sum(s1_ords)/len(s1_ords) <= 5.0) if s1_ords else (avg_s1f <= (15.6 if MEET == "2" else 14.1) if avg_s1f > 0 else False)

        # 최근 14일 조교 일수 계산
        tr_dates = [d for d in train_db.get(hr_name, set()) if cut_14d <= d < RC_DATE]
        tr_days = len(tr_dates) if train_db else -1

        wg_str = str(h.get("wgHr", "") or "").strip()
        cur_gear = gear_dis.get("gear", {}).get(hr_name, str(h.get("hrTool", "") or ""))
        cur_dis = gear_dis.get("disease", {}).get(hr_name, "")

        horses.append({
            "no": ac.parse_int_safe(h.get("chulNo", 0)), "name": hr_name,
            "age": ac.parse_int_safe(h.get("age", 9)) or 9, "jk": h.get("jkName", ""), "tr": h.get("trName", ""),
            "dist": target_dist, "budam": float(h.get("wgBudam", 0) or 0), "rank": str(h.get("rank", "") or "").strip(),
            "rating": ac.parse_int_safe(h.get("rating", 0)), "tool": cur_gear,
            "wg_hr": wg_str, "wg_val": ac.parse_wg_num(wg_str), "cnt_t": real_cnt_t,
            "hist": p_hist, "is_front": is_front, "avg_s1f": avg_s1f, "avg_g3f": avg_g3f, "avg_g1f": avg_g1f,
            "dist_best": f"{min(same_dist_rt):.1f}초" if same_dist_rt else "-",
            "dist_avg": f"{sum(same_dist_rt)/len(same_dist_rt):.1f}초" if same_dist_rt else "-",
            "actual_ord": actual_ord_map.get((rc_no, hr_name), "-"),
            "train_days": tr_days, "disease_info": cur_dis
        })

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
            "마번": int(h["no"]), "마명": h["name"], "기수": h["jk"], "조교사": h["tr"],
            "부중": round(float(h["budam"]), 1), "각질": "선행/선입" if h["is_front"] else "추입/자유",
            "해당거리최고": h["dist_best"], "해당거리평균": h["dist_avg"],
            "평균S1F": round(float(h["adj_s1f"]), 1) if h["adj_s1f"] > 0 else "-",
            "평균G3F": round(float(h["avg_g3f"]), 1) if h["avg_g3f"] < 99 else "-",
            "평균G1F": round(float(h["avg_g1f"]), 1) if h["avg_g1f"] < 99 else "-",
            "채점상세": h["reason_str"], "복병구분": dh,
        })
        rows.append(r)

    sh_name = f"{rc_no}경주({target_dist}m)"
    return sh_name, (pd.DataFrame(rows), r_type, r_badge), horses

if st.button("🚀 전체 경주 분석 실행 (0.5초 초고속 분석)", type="primary", use_container_width=True):
    hist_all, trial_map, train_db, saved_entries, saved_gd, saved_chg = kp.load_local_dbs(MEET)
    cached_dist, cached_tw = load_cached_baselines()
    is_past_date = (RC_DATE < datetime.now().strftime("%Y%m%d"))

    entries = [x for x in saved_entries if str(x.get("meet")) == MEET and str(x.get("rcDate")) == RC_DATE]
    is_past_replay = False

    if not entries and hist_all:
        entries = [x for x in hist_all if str(x.get("meetCode")) == MEET and str(x.get("rcDate")) == RC_DATE]
        is_past_replay = bool(entries)

    if not entries:
        st.error(f"❌ [{MEET_NAME}] {RC_DATE} 출전표가 DB에 없습니다. 해당 날짜의 `*dacom01*.rpt` 파일을 업로드 후 [DB에 저장]을 눌러주세요.")
        st.stop()


    actual_ord_map = {}
    if is_past_date and hist_all:
        for x in hist_all:
            if str(x.get("meetCode")) == MEET and str(x.get("rcDate")) == RC_DATE:
                o_val = ac.parse_int_safe(x.get("ord", 99))
                actual_ord_map[(ac.parse_int_safe(x.get("rcNo", 0)), str(x.get("hrName", "")).strip())] = f"{o_val}착" if o_val < 90 else "중지/제외"

    # 해당 경마장의 기준일 이전 과거 성적 DB 구성
    hist_by_horse = {}
    meet_hist = []
    for x in hist_all:
        if str(x.get("meetCode")) == MEET and str(x.get("rcDate", "")) < RC_DATE:
            meet_hist.append(x)
            nm = str(x.get("hrName", "")).strip()
            if nm:
                hist_by_horse.setdefault(nm, []).append(x)

    raw_hist_df = pd.DataFrame(meet_hist)
    if not raw_hist_df.empty:
        raw_hist_df["meet"] = MEET_NAME

    ctx = {
        "meet": MEET, "meet_name": MEET_NAME, "rc_date": RC_DATE, "today_track": TODAY_TRACK,
        "entries": entries, "hist_by_horse": hist_by_horse,
        "raw_hist_df": raw_hist_df, "cached_dist": cached_dist, "cached_tw": cached_tw,
        "trial_map": trial_map, "train_db": train_db,
        "gear_dis": saved_gd,
        "changes": saved_chg,
        "actual_ord_map": actual_ord_map,
        "top5_jk": ac.get_top5_people_2m(raw_hist_df, RC_DATE, "jkName", "기수", min_cnt=10),
        "top5_tr": ac.get_top5_people_2m(raw_hist_df, RC_DATE, "trName", "조교사", min_cnt=10),
        "combo_pairs": ac.get_combo_pairs(raw_hist_df, RC_DATE),
        "high_div_jks": ac.get_high_div_jockeys(raw_hist_df, RC_DATE),
        "is_past_date": is_past_date, "is_past_replay": is_past_replay,
    }

    rc_nos = sorted(list(set(int(x.get("rcNo", 0)) for x in entries if int(x.get("rcNo", 0)) > 0)))
    race_tables, race_horses = {}, {}
    for rc_no in rc_nos:
        sh_name, tbl_pack, h_list = analyze_single_race(rc_no, ctx)
        if sh_name:
            race_tables[sh_name] = tbl_pack
            race_horses[sh_name] = h_list

    st.session_state["kra_ctx"] = ctx
    st.session_state["race_tables"] = race_tables
    st.session_state["race_horses"] = race_horses

def rerun_single_race_cb(rc_num):
    ctx = st.session_state.get("kra_ctx")
    if not ctx:
        return
    ctx.setdefault("manual_exclude", {})[rc_num] = st.session_state.get(f"excl_nos_{rc_num}", [])
    _, _, _, fresh_ent, fresh_gd, fresh_chg = kp.load_local_dbs(ctx["meet"])

    sub_ent = [x for x in fresh_ent if str(x.get("meet")) == ctx["meet"] and str(x.get("rcDate")) == ctx["rc_date"] and int(x.get("rcNo", 0)) == rc_num]
    if sub_ent:
        ctx["entries"] = [x for x in ctx["entries"] if int(x.get("rcNo", 0)) != rc_num] + sub_ent
    ctx["gear_dis"] = fresh_gd
    ctx["changes"] = fresh_chg

    new_sh, new_pack, new_h = analyze_single_race(rc_num, ctx)
    if new_sh:
        st.session_state["kra_ctx"] = ctx
        st.session_state["race_tables"][new_sh] = new_pack
        st.session_state["race_horses"][new_sh] = new_h
        st.session_state["reanalyzed_msg"] = f"✅ {rc_num}경주 최신 RPT 변경사항 반영 완료!"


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
    # 해당 경주 전체 출주마 목록(제외 복원용 원본 기준)에서 제외 마번 선택 바 제공
    all_rc_horses = [
        (ac.parse_int_safe(x.get("chulNo", 0)), str(x.get("hrName", "")).strip())
        for x in ctx["entries"]
        if int(x.get("rcNo", 0)) == rc_num and not ac.is_scratched(x)
    ]
    all_rc_horses = sorted(list(set(all_rc_horses)), key=lambda t: t[0])
    no_to_label = {no: f"{no}번 {nm}" for no, nm in all_rc_horses}

    c_ex1, c_ex2 = st.columns([4, 1])
    with c_ex1:
        st.multiselect(
            "🚫 제외 마번 선택 (출전취소·경주제외 마번을 고른 뒤 우측 [재분석] 버튼을 누르세요)",
            options=[no for no, _ in all_rc_horses],
            default=ctx.get("manual_exclude", {}).get(rc_num, []),
            format_func=lambda no: no_to_label.get(no, f"{no}번"),
            key=f"excl_nos_{rc_num}",
        )
    with c_ex2:
        st.write("")
        st.button(
            "🚫 제외 적용 재분석",
            key=f"btn_excl_{rc_num}",
            use_container_width=True,
            on_click=rerun_single_race_cb,
            args=(rc_num,),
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
