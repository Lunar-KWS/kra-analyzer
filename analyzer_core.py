import os, re, requests, pandas as pd
from datetime import datetime, timedelta
from openpyxl.styles import PatternFill, Alignment, Font
from track_visualizer import draw_track_diagram_excel

try:
    import streamlit as st
    SERVICE_KEY = st.secrets["SERVICE_KEY"]
except Exception:
    SERVICE_KEY = os.environ.get("SERVICE_KEY", "")

HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

import time

def fetch(path, q):
    host = "apis." + "data.go.kr"
    url = f"https://{host}{path}?serviceKey={SERVICE_KEY}&{q}&_type=json"
    for attempt in range(4):
        try:
            r = requests.get(url, headers=HEADERS, timeout=20)
            if r.status_code == 200:
                js = r.json()
                if "response" in js:
                    it = js['response']['body']['items']
                    d = it.get('item', []) if it else []
                    return d if isinstance(d, list) else [d]
        except Exception:
            pass
        time.sleep(0.8 * (attempt + 1))
    return []


def parse_wg_num(wg_str):
    m = re.match(r"(\d+)", str(wg_str or "").strip())
    return int(m.group(1)) if m else 0

def parse_int_safe(val):
    s = str(val or "").strip()
    return int(float(s)) if re.match(r"^-?\d+(\.\d+)?$", s) else 0

def is_scratched(h: dict) -> bool:
    all_vals = " ".join(str(v) for v in h.values() if v is not None)
    if any(k in all_vals for k in ("취소", "제외", "실격")):
        return True
    if str(h.get("jkName", "") or "").strip() in ("", "-", "없음"):
        return True
    return float(h.get("wgBudam", 0) or 0) <= 0

def get_top5_people_2m(hist_df: pd.DataFrame, rc_date_str: str, col_name: str, label: str, min_cnt: int = 10) -> list:
    if hist_df.empty or col_name not in hist_df.columns:
        return []
    dt_2m_ago = (datetime.strptime(rc_date_str, "%Y%m%d") - timedelta(days=60)).strftime("%Y%m%d")
    sub = hist_df[(hist_df["rcDate"].astype(str) >= dt_2m_ago) & (hist_df["rcDate"].astype(str) < rc_date_str)].copy()
    if sub.empty:
        return []
    sub["ord_num"] = pd.to_numeric(sub["ord"], errors="coerce").fillna(99)
    sub = sub[sub["ord_num"] < 90]
    sub["is_place"] = (sub["ord_num"] <= 3).astype(int)
    st_df = sub.groupby(col_name).agg(rides=("ord_num", "count"), places=("is_place", "sum")).reset_index()
    st_df = st_df[st_df["rides"] >= min_cnt]
    if st_df.empty:
        return []
    st_df["rate"] = (st_df["places"] / st_df["rides"] * 100.0).round(1)
    return st_df.sort_values(by=["rate", "places"], ascending=[False, False]).head(5)[col_name].tolist()

def get_combo_pairs(hist_df: pd.DataFrame, rc_date_str: str) -> set:
    if hist_df.empty or "trName" not in hist_df.columns or "jkName" not in hist_df.columns:
        return set()
    dt_2m = (datetime.strptime(rc_date_str, "%Y%m%d") - timedelta(days=60)).strftime("%Y%m%d")
    sub = hist_df[(hist_df["rcDate"].astype(str) >= dt_2m) & (hist_df["rcDate"].astype(str) < rc_date_str)].copy()
    sub["ord_num"] = pd.to_numeric(sub["ord"], errors="coerce").fillna(99)
    sub = sub[sub["ord_num"] < 90]
    sub["is_place"] = (sub["ord_num"] <= 3).astype(int)
    st_df = sub.groupby(["trName", "jkName"]).agg(cnt=("ord_num", "count"), plc=("is_place", "sum")).reset_index()
    st_df = st_df[(st_df["cnt"] >= 3) & ((st_df["plc"] / st_df["cnt"]) >= 0.45)]
    return set(zip(st_df["trName"], st_df["jkName"]))

def get_high_div_jockeys(hist_df: pd.DataFrame, rc_date_str: str) -> set:
    if hist_df.empty or "plcOdds" not in hist_df.columns:
        return set()
    dt_3m = (datetime.strptime(rc_date_str, "%Y%m%d") - timedelta(days=90)).strftime("%Y%m%d")
    sub = hist_df[(hist_df["rcDate"].astype(str) >= dt_3m) & (hist_df["rcDate"].astype(str) < rc_date_str)].copy()
    sub["ord_num"] = pd.to_numeric(sub["ord"], errors="coerce").fillna(99)
    sub["plc_odds"] = pd.to_numeric(sub["plcOdds"], errors="coerce").fillna(0.0)
    hits = sub[(sub["ord_num"] <= 3) & (sub["plc_odds"] >= 3.0)]
    if hits.empty:
        return set()
    vc = hits["jkName"].value_counts()
    return set(vc[vc >= 2].index.tolist())

def load_1y_history(meet: str, meet_name: str) -> list:
    os.makedirs("cache", exist_ok=True)
    cache_path = os.path.join("cache", f"hist_1y_{meet_name}.pkl")
    now_dt = datetime.now()
    cutoff_1y = (now_dt - timedelta(days=365)).strftime("%Y%m%d")
    cached_rows, latest_date = [], ""
    if os.path.exists(cache_path):
        try:
            df_c = pd.read_pickle(cache_path)
            if not df_c.empty:
                cached_rows = [x for x in df_c.to_dict("records") if str(x.get("rcDate", "")) >= cutoff_1y]
                if cached_rows:
                    latest_date = max(str(x.get("rcDate", "")) for x in cached_rows)
        except Exception:
            cached_rows = []
    start_dt = (datetime.strptime(latest_date, "%Y%m%d") + timedelta(days=1)) if latest_date else (now_dt - timedelta(days=365))
    new_rows = []
    for i in range(max(0, (now_dt - start_dt).days) + 1):
        d = start_dt + timedelta(days=i)
        if d.weekday() in (4, 5, 6) and d.strftime("%Y%m%d") < now_dt.strftime("%Y%m%d"):
            rows = fetch("/B551015/API214_1/RaceDetailResult_1", f"pageNo=1&numOfRows=300&meet={meet}&rc_date={d.strftime('%Y%m%d')}")
            if rows:
                new_rows.extend(rows)
    merged = {}
    for x in (cached_rows + new_rows):
        d_s = str(x.get("rcDate", ""))
        if d_s >= cutoff_1y:
            merged[(d_s, parse_int_safe(x.get("rcNo", 0)), str(x.get("hrName", "")).strip())] = x
    final_list = list(merged.values())
    if final_list and new_rows:
        pd.DataFrame(final_list).to_pickle(cache_path)
    return final_list


def build_formation_grid(horses, meet="1", stage="3c"):
    ranked = sorted(horses, key=lambda x: (-x["final_score"], x["no"]))
    top3_nos = {h["no"] for h in ranked[:3]}
    dark_nos = {h["no"] for h in ranked[3:] if h.get("upset_score", 0) >= 15}
    def get_metric(h):
        hist = h.get("hist", [])
        s1 = h["adj_s1f"] if h.get("adj_s1f", 0) > 0 else (17.5 if meet == "2" else 14.5)
        g3 = h["avg_g3f"] if h.get("avg_g3f", 99) < 99 else (51.0 if meet == "2" else 38.8)
        g1 = h["avg_g1f"] if h.get("avg_g1f", 99) < 99 else (17.8 if meet == "2" else 13.8)
        c3s = [x["c3_ord"] for x in hist[:3] if x.get("c3_ord", 99) < 90]
        c3_avg = (sum(c3s) / len(c3s)) if c3s else (3.5 if h.get("is_front") else 7.5)
        return (c3_avg * 0.6 + s1 * 0.4) if stage == "3c" else (c3_avg * 0.35 + g3 * 0.45 + g1 * 0.2)
    sorted_h = sorted(horses, key=lambda x: (get_metric(x), x["no"]))
    n, is_jeju = len(sorted_h), (str(meet) == "2")
    col_assign = {}
    for idx, h in enumerate(sorted_h):
        rc = 4 if idx == 0 else (3 if idx < max(2, n * 0.35) else (2 if idx < max(4, n * 0.7) else (1 if idx < n - 1 else 0)))
        col_assign[h["no"]] = rc if is_jeju else (4 - rc)
    grid = [["" for _ in range(5)] for _ in range(4)]
    col_order = range(4, -1, -1) if is_jeju else range(5)
    for h in sorted(horses, key=lambda x: -x["no"]):
        no, c = h["no"], col_assign[h["no"]]
        pref = [3, 2, 1, 0] if no <= 3 else ([2, 1, 3, 0] if no <= 6 else ([1, 0, 2, 3] if no <= 9 else [0, 1, 2, 3]))
        placed = False
        for r in pref:
            if grid[r][c] == "":
                grid[r][c], placed = no, True; break
        if not placed:
            for r in pref:
                for cc in col_order:
                    if grid[r][cc] == "":
                        grid[r][cc], placed = no, True; break
                if placed: break
    return grid, top3_nos, dark_nos

def save_race_sheet(writer, horses, rc_no, target_dist, is_past_date, meet="1"):
    ranked = sorted(horses, key=lambda x: (-x["final_score"], x["no"]))
    res_list = []
    for idx, h in enumerate(ranked, start=1):
        hist, feat = h["hist"], h.get("feat", {})
        u_sc, u_rsn = h.get("upset_score", 0), h.get("upset_reason", "-")
        dh = f"주력({u_rsn})" if idx <= 3 and u_sc >= 20 else ("주력(상위권)" if idx <= 3 else (f"🔥강력복병({u_rsn})" if u_sc >= 25 else (f"⚡주의복병({u_rsn})" if u_sc >= 15 else "-")))
        row = {"예상순위": idx, "종합점수": h["final_score"], "복병지수": u_sc}
        if is_past_date: row["실제착순"] = h["actual_ord"]
        row.update({"마번": h["no"], "마명": h["name"], "등급": h["rank"], "기수": h["jk"], "조교사": h["tr"], "부담중량": h["budam"], "각질": "선행/선입" if h["is_front"] else "추입/자유", "해당거리최고기록": h["dist_best"], "해당거리평균기록": h["dist_avg"], "스피드지수": feat.get("avg_spd", "-"), "최고환산기록": f"{feat['best_conv']}초" if feat.get("best_conv", 0) > 0 else "-", "최근3전환산평균": f"{feat['recent3_conv']}초" if feat.get("recent3_conv", 0) > 0 else "-", "스피드 변화": feat.get("trend_slope", 0.0), "평균S1F": h["adj_s1f"] if h["adj_s1f"] > 0 else "-", "평균G3F": h["avg_g3f"] if h["avg_g3f"] < 99 else "-", "평균G1F": h["avg_g1f"] if h["avg_g1f"] < 99 else "-", "직전주로": hist[0]["track"] if hist else "주심/신마", "채점상세내역": h["reason_str"], "복병구분": dh})
        res_list.append(row)
    sh_name = f"{rc_no}경주({target_dist}m)"
    pd.DataFrame(res_list).to_excel(writer, sheet_name=sh_name, index=False)
    ws = writer.sheets[sh_name]
    f_top, f_dark = PatternFill("solid", fgColor="FFF2CC"), PatternFill("solid", fgColor="D9E1F2")
    for r_i in range(2, ws.max_row + 1):
        dv = str(ws.cell(row=r_i, column=ws.max_column).value or "")
        if r_i <= 4:
            for c in ws[r_i]: c.fill = f_top
        elif "🔥강력복병" in dv or "⚡주의복병" in dv:
            for c in ws[r_i]: c.fill = f_dark
    draw_track_diagram_excel(ws, horses, meet=meet)

def load_trial_map(meet: str, rc_date_str: str) -> dict:
    trial_map = {}
    # 최근 주행심사 합격마 데이터 1,000건(약 4개월치) 일괄 조회
    for p in range(1, 3):
        rows = fetch("/B551015/API41_1/trialResult_1", f"pageNo={p}&numOfRows=500&meet={meet}")
        if not rows:
            break
        for x in rows:
            d_s = str(x.get("rcDate", ""))
            if not d_s or d_s >= rc_date_str:
                continue
            nm = str(x.get("hrName", "")).strip()
            hno = str(x.get("hrNo", "")).strip().lstrip("0")
            if nm and (nm not in trial_map or d_s > str(trial_map[nm].get("rcDate", ""))):
                trial_map[nm] = x
            if hno and (hno not in trial_map or d_s > str(trial_map[hno].get("rcDate", ""))):
                trial_map[hno] = x
    return trial_map

