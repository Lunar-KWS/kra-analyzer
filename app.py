import io, base64, pandas as pd
import streamlit as st
from datetime import datetime, timedelta
from time_converter import load_cached_baselines, build_converted_records
from rules import evaluate_race
import analyzer_core as ac
from track_visualizer import build_track_png

st.set_page_config(page_title="KRA 경마 통합 분석기", page_icon="🏇", layout="wide")
st.title("🏇 한국마사회 경마 통합 필승공식 & 복병 분석기")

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

if st.button("🚀 전체 경주 분석 실행", type="primary", use_container_width=True):
    with st.spinner(f"[{MEET_NAME}] {RC_DATE} ({TODAY_TRACK}주로) 데이터 분석 중..."):
        is_past_date = (RC_DATE < datetime.now().strftime("%Y%m%d"))
        cached_dist, cached_tw = load_cached_baselines()
        hist_all = ac.load_1y_history(MEET, MEET_NAME)

        actual_ord_map = {}
        if is_past_date:
            for x in hist_all:
                if str(x.get("rcDate")) == RC_DATE:
                    o_val = ac.parse_int_safe(x.get("ord", 99))
                    actual_ord_map[(ac.parse_int_safe(x.get("rcNo", 0)), str(x.get("hrName", "")).strip())] = f"{o_val}착" if o_val < 90 else "중지/제외"

        entries = []
        for p in range(1, 4):
            c = ac.fetch("/B551015/API26_2/entrySheet_2", f"pageNo={p}&numOfRows=200&meet={MEET}&rc_date={RC_DATE}")
            if not c: break
            entries.extend([x for x in c if str(x.get("rcDate")) == RC_DATE])

        is_past_replay = False
        if not entries:
            entries = [x for x in hist_all if str(x.get("rcDate")) == RC_DATE]
            is_past_replay = bool(entries)

        if not entries:
            st.error(f"❌ [{MEET_NAME}] {RC_DATE} 경주 데이터가 없습니다. 날짜를 확인해 주세요.")
            st.stop()

        rc_nos = sorted(list(set(int(x.get("rcNo", 0)) for x in entries if int(x.get("rcNo", 0)) > 0)))
        sec_all = []
        for p in range(1, 15):
            c = ac.fetch("/B551015/API37_1/sectionRecord_1", f"pageNo={p}&numOfRows=100&meet={MEET}&rc_date={RC_DATE}")
            if not c: break
            sec_all.extend(c)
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

        top5_jk = ac.get_top5_people_2m(raw_hist_df, RC_DATE, "jkName", "기수", min_cnt=10)
        top5_tr = ac.get_top5_people_2m(raw_hist_df, RC_DATE, "trName", "조교사", min_cnt=10)
        combo_pairs = ac.get_combo_pairs(raw_hist_df, RC_DATE)
        high_div_jks = ac.get_high_div_jockeys(raw_hist_df, RC_DATE)

        s1_off, g3_off, g1_off = (0.5, 0.7, 0.5) if MEET == "4" else (0.0, 0.0, 0.0)
        g3_max, g1_max = (62.0, 23.0) if MEET == "2" else (46.0, 18.0)

        race_tables, race_horses = {}, {}
        excel_buf = io.BytesIO()
        writer = pd.ExcelWriter(excel_buf, engine="openpyxl")

        for rc_no in rc_nos:
            targets = [x for x in entries if int(x.get("rcNo", 0)) == rc_no and not ac.is_scratched(x)]
            if not targets: continue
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
                horses.append({"no": ac.parse_int_safe(h.get("chulNo", 0)), "name": hr_name, "age": ac.parse_int_safe(h.get("age", 9)) or 9, "jk": h.get("jkName", ""), "tr": h.get("trName", ""), "dist": target_dist, "budam": float(h.get("wgBudam", 0) or 0), "rank": str(h.get("rank", "") or "").strip(), "rating": ac.parse_int_safe(h.get("rating", 0)), "tool": str(h.get("hrTool", "") or "").strip(), "wg_hr": wg_str, "wg_val": ac.parse_wg_num(wg_str), "cnt_t": ac.parse_int_safe(h.get("rcCntT", 0)) if not is_past_replay else len(raw_my_h), "hist": p_hist, "is_front": is_front, "avg_s1f": avg_s1f, "avg_g3f": avg_g3f, "avg_g1f": avg_g1f, "dist_best": f"{min(same_dist_rt):.1f}초" if same_dist_rt else "-", "dist_avg": f"{sum(same_dist_rt)/len(same_dist_rt):.1f}초" if same_dist_rt else "-", "actual_ord": actual_ord_map.get((rc_no, hr_name), "-")})

            evaluate_race(horses, MEET, TODAY_TRACK, RC_DATE, top_jockeys=top5_jk, top_trainers=top5_tr, combo_pairs=combo_pairs, high_div_jockeys=high_div_jks)
            ranked = sorted(horses, key=lambda x: (-x["final_score"], x["no"]))
            rows = []
            for idx, h in enumerate(ranked, start=1):
                u_sc, u_rsn = h.get("upset_score", 0), h.get("upset_reason", "-")
                dh = f"주력({u_rsn})" if idx <= 3 and u_sc >= 20 else ("주력" if idx <= 3 else (f"🔥강력복병({u_rsn})" if u_sc >= 25 else (f"⚡주의복병({u_rsn})" if u_sc >= 15 else "-")))
                r = {"예상순위": idx, "종합점수": h["final_score"], "복병지수": u_sc}
                if is_past_date: r["실제착순"] = h["actual_ord"]
                r.update({"마번": h["no"], "마명": h["name"], "기수": h["jk"], "조교사": h["tr"], "부중": h["budam"], "각질": "선행/선입" if h["is_front"] else "추입/자유", "해당거리최고": h["dist_best"], "해당거리평균": h["dist_avg"], "평균S1F": h["adj_s1f"] if h["adj_s1f"] > 0 else "-", "평균G3F": h["avg_g3f"] if h["avg_g3f"] < 99 else "-", "평균G1F": h["avg_g1f"] if h["avg_g1f"] < 99 else "-", "채점상세": h["reason_str"], "복병구분": dh})
                rows.append(r)

            df_race = pd.DataFrame(rows)
            sh_name = f"{rc_no}경주({target_dist}m)"
            race_tables[sh_name] = df_race
            race_horses[sh_name] = horses
            df_race.to_excel(writer, sheet_name=sh_name, index=False)

        writer.close()
        st.success(f"✅ [{MEET_NAME}] {RC_DATE} 전체 {len(race_tables)}개 경주 분석 완료!")
        st.download_button("📥 분석결과 엑셀 다운로드", data=excel_buf.getvalue(), file_name=f"{MEET_NAME}_분석_{RC_DATE}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        tabs = st.tabs(list(race_tables.keys()))
        for tab, (sh_name, df_t) in zip(tabs, race_tables.items()):
            with tab:
                st.dataframe(df_t, use_container_width=True, hide_index=True)
                st.caption("🏇 경주 구간별 전개 예상도 (상단: 3F 진입 지점 / 하단: G1F ➔ Goal 결승선 200m 전)")
                                png_b64 = base64.b64encode(build_track_png(race_horses[sh_name], meet=MEET)).decode("utf-8")
                zoom_html = f'''<div id="box" style="width:100%;overflow:hidden;border:1px solid #e0e0e0;border-radius:10px;background:#fff;touch-action:none;">
                  <img id="pic" src="data:image/png;base64,{png_b64}" style="width:100%;height:auto;display:block;transform-origin:0 0;"/>
                </div>
                <script>
                  const box=document.getElementById("box"), pic=document.getElementById("pic");
                  let sc=1, px=0, py=0, d0=0, x0=0, y0=0, drag=false;
                  const dist=(t)=>Math.hypot(t[0].clientX-t[1].clientX, t[0].clientY-t[1].clientY);
                  const upd=()=>{{ pic.style.transform=`translate(${{px}}px,${{py}}px) scale(${{sc}})`; }};
                  box.addEventListener("touchstart",e=>{{
                    if(e.touches.length===2){{ d0=dist(e.touches); }}
                    else if(e.touches.length===1 && sc>1){{ drag=true; x0=e.touches[0].clientX-px; y0=e.touches[0].clientY-py; }}
                  }},{{passive:false}});
                  box.addEventListener("touchmove",e=>{{
                    e.preventDefault();
                    if(e.touches.length===2 && d0>0){{
                      const d1=dist(e.touches); sc=Math.min(4,Math.max(1,sc*(d1/d0))); d0=d1;
                      if(sc===1){{ px=0; py=0; }} upd();
                    }} else if(e.touches.length===1 && drag && sc>1){{
                      px=e.touches[0].clientX-x0; py=e.touches[0].clientY-y0; upd();
                    }}
                  }},{{passive:false}});
                  box.addEventListener("touchend",()=>{{ drag=false; }});
                  box.addEventListener("dblclick",()=>{{ sc=1; px=0; py=0; upd(); }});
                </script>'''
                st.components.v1.html(zoom_html, height=230, scrolling=False)





