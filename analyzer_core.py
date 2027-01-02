import os, re, time, requests, pandas as pd
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from openpyxl.styles import PatternFill, Alignment, Font
from track_visualizer import draw_track_diagram_excel

try:
    import streamlit as st
    SERVICE_KEY = st.secrets["SERVICE_KEY"]
except Exception:
    SERVICE_KEY = os.environ.get("SERVICE_KEY", "")

HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
_SESSION = requests.Session()
_SESSION.headers.update(HEADERS)

def fetch(path, q, retries=2, timeout=8):
    host = "apis." + "data.go.kr"
    url = f"https://{host}{path}?serviceKey={SERVICE_KEY}&{q}&_type=json"
    for attempt in range(retries):
        try:
            r = _SESSION.get(url, timeout=timeout)
            if r.status_code == 200:
                js = r.json()
                if "response" in js:
                    it = js["response"]["body"]["items"]
                    d = it.get("item", []) if it else []
                    return d if isinstance(d, list) else [d]
        except Exception:
            pass
        if attempt < retries - 1:
            time.sleep(0.4 * (attempt + 1))
    return []

def fetch_many(tasks, max_workers=8):
    """(path, query) 튜플 리스트를 최대 8개 스레드로 동시 수집"""
    if not tasks:
        return []
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = [ex.submit(fetch, p, q) for p, q in tasks]
        results = []
        for f in futures:
            res = f.result()
            if res:
                results.extend(res)
        return results

def parse_wg_num(wg_str):
    m = re.match(r"(\d+)", str(wg_str or "").strip())
    return int(m.group(1)) if m else 0

def parse_int_safe(val):
    s = str(val or "").strip()
    return int(float(s)) if re.match(r"^-?\d+(\.\d+)?$", s) else 0

def is_scratched(h: dict) -> bool:
    if not isinstance(h, dict):
        return True
    check_keys = ("ordBigo", "bigo", "cancle", "cancel", "status", "chgItem", "chgReason", "rcRslt", "remarks")
    for k in check_keys:
        val = str(h.get(k, "") or "").strip()
        if any(w in val for w in ("취소", "제외", "실격", "중지")):
            return True
    all_vals = " ".join(str(v) for v in h.values() if v is not None)
    if any(w in all_vals for w in ("출전취소", "경주제외", "출전제외", "발주제외", "마필취소")):
        return True
    jk = str(h.get("jkName", "") or "").strip()
    if jk in ("", "-", "없음", "취소", "제외"):
        return True
    try:
        if float(h.get("wgBudam", 0) or 0) <= 0:
            return True
    except Exception:
        return True
    return False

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
    today_str = now_dt.strftime("%Y%m%d")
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
    tasks = []
    for i in range(max(0, (now_dt - start_dt).days) + 1):
        d = start_dt + timedelta(days=i)
        d_s = d.strftime("%Y%m%d")
        if d.weekday() in (4, 5, 6) and d_s < today_str:
            tasks.append(("/B551015/API214_1/RaceDetailResult_1", f"pageNo=1&numOfRows=300&meet={meet}&rc_date={d_s}"))
    new_rows = fetch_many(tasks, max_workers=8)
    merged = {}
    for x in (cached_rows + new_rows):
        d_s = str(x.get("rcDate", ""))
        if d_s >= cutoff_1y:
            merged[(d_s, parse_int_safe(x.get("rcNo", 0)), str(x.get("hrName", "")).strip())] = x
    final_list = list(merged.values())
    if final_list and new_rows:
        pd.DataFrame(final_list).to_pickle(cache_path)
    return final_list

def fetch_entries_fallback(meet: str, rc_date: str) -> list:
    """1순위 OpenAPI(API26_2) -> 2순위 KRA 공식 출마표 웹페이지 직접 파싱 우회"""
    # 1순위: 공공데이터포털 API26_2 빠른 조회 (타임아웃 시 즉시 다음 단계로 우회)
    ent_tasks = [("/B551015/API26_2/entrySheet_2", f"pageNo={p}&numOfRows=500&meet={meet}&rc_date={rc_date}") for p in (1, 2)]
    raw = fetch_many(ent_tasks, max_workers=2)
    entries = [x for x in raw if isinstance(x, dict) and str(x.get("rcDate")) == rc_date]
    if entries:
        return entries

    # 2순위: KRA 공식 출마표 웹페이지(race.kra.co.kr) 직접 파싱 우회
    try:
        from bs4 import BeautifulSoup
        url = f"https://kra.co.kr{meet}&rcDate={rc_date}"
        r = _SESSION.get(url, timeout=10)
        r.encoding = "euc-kr"
        if r.status_code == 200 and "출마표" in r.text:
            soup = BeautifulSoup(r.text, "html.parser")
            cur_rc, cur_dist, cur_rank = 0, 1200, ""
            for tbl in soup.find_all("table"):
                cap_txt = tbl.get_text(" ", strip=True)
                m_rc = re.search(r"제?\s*(\d+)\s*경주", cap_txt)
                m_dist = re.search(r"(\d{3,4})\s*m", cap_txt, re.I)
                if m_rc and m_dist:
                    cur_rc = int(m_rc.group(1))
                    cur_dist = int(m_dist.group(1))
                    m_rk = re.search(r"([국혼]\d등급|오픈)", cap_txt)
                    cur_rank = m_rk.group(1) if m_rk else ""
                for tr in tbl.find_all("tr"):
                    tds = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
                    if len(tds) >= 7 and tds[0].isdigit() and 1 <= int(tds[0]) <= 16 and cur_rc > 0:
                        no = int(tds[0])
                        hr_name = re.sub(r"\(.*?\)", "", tds[1]).strip()
                        budam = 0.0
                        jk_name, tr_name = "", ""
                        for cell in tds[2:]:
                            if re.match(r"^\d{2}(\.\d)?$", cell) and 48.0 <= float(cell) <= 65.0:
                                budam = float(cell)
                            elif re.match(r"^[가-힣]{2,4}$", cell) and not jk_name:
                                jk_name = cell
                            elif re.match(r"^[가-힣]{2,4}$", cell) and jk_name and not tr_name:
                                tr_name = cell
                        if hr_name and budam > 0:
                            entries.append({
                                "rcDate": rc_date, "rcNo": cur_rc, "rcDist": cur_dist,
                                "chulNo": no, "hrName": hr_name, "jkName": jk_name,
                                "trName": tr_name, "wgBudam": budam, "rank": cur_rank,
                                "ordBigo": tds[-1] if any(w in tds[-1] for w in ("취소", "제외")) else ""
                            })
    except Exception:
        pass
    return entries
