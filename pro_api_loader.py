from datetime import datetime, timedelta
from analyzer_core import fetch

def load_all_pro_data(meet: str, rc_date_str: str) -> dict:
    dt_target = datetime.strptime(rc_date_str, "%Y%m%d")
    cutoff_45d = (dt_target - timedelta(days=45)).strftime("%Y%m%d")

    trial_map = {}
    trial_meet = "3" if str(meet) == "4" else str(meet)
    months_4 = sorted(list(set((dt_target - timedelta(days=d)).strftime("%Y%m") for d in range(0, 125, 25))), reverse=True)
    trial_endpoints = ["/B551015/API336/jejuTrialResult_1", "/B551015/API336/trialResult_1"] if trial_meet == "2" else ["/B551015/API20_1/ridingTestResult_1"]
    for ep in trial_endpoints:
        for ym in months_4:
            rows = fetch(ep, f"pageNo=1&numOfRows=500&meet={trial_meet}&tr_month={ym}")
            if not rows:
                continue
            for x in rows:
                d_s = str(x.get("trainDate", "") or x.get("trDate", "") or x.get("rcDate", ""))
                if not d_s or d_s >= rc_date_str:
                    continue
                if str(x.get("passFlag", "")).strip() == "불합격":
                    continue
                nm = str(x.get("hrName", "")).strip()
                hno = str(x.get("hrNo", "")).strip().lstrip("0")
                prev_nm_d = str(trial_map.get(nm, {}).get("trainDate", "") or trial_map.get(nm, {}).get("trDate", "") or trial_map.get(nm, {}).get("rcDate", ""))
                prev_hno_d = str(trial_map.get(hno, {}).get("trainDate", "") or trial_map.get(hno, {}).get("trDate", "") or trial_map.get(hno, {}).get("rcDate", ""))
                if nm and (nm not in trial_map or d_s > prev_nm_d):
                    trial_map[nm] = x
                if hno and (hno not in trial_map or d_s > prev_hno_d):
                    trial_map[hno] = x

        if trial_map:
            break

    sec6_map = {}
    for p in range(1, 4):
        rows = fetch("/B551015/API6_1/raceSectionRecord_1", f"pageNo={p}&numOfRows=500&meet={meet}")
        if not rows:
            break
        for x in rows:
            d_s = str(x.get("rcDate", ""))
            if not d_s or d_s >= rc_date_str:
                continue
            nm = str(x.get("hrName", "")).strip()
            if nm:
                sec6_map.setdefault(nm, []).append(x)

    train_days = {}
    for i in range(1, 15):
        d_s = (dt_target - timedelta(days=i)).strftime("%Y%m%d")
        rows = fetch("/B551015/API18_1/dailyTraining_1", f"pageNo=1&numOfRows=300&meet={meet}&tr_date={d_s}")
        for x in rows:
            nm = str(x.get("hrName", "")).strip()
            if nm:
                train_days.setdefault(nm, set()).add(d_s)
    train_cnt_map = {k: len(v) for k, v in train_days.items()}

    disease_map = {}
    rows_dis = fetch("/B551015/API33/horseDisease_1", f"pageNo=1&numOfRows=500&meet={meet}")
    for x in rows_dis:
        d_s = str(x.get("trmtDate", "") or x.get("rcDate", "") or "")
        if cutoff_45d <= d_s < rc_date_str:
            nm = str(x.get("hrName", "")).strip()
            d_name = str(x.get("illName", "") or x.get("dsName", "") or "진료이력").strip()
            if nm:
                disease_map[nm] = f"{d_name}({d_s[4:6]}/{d_s[6:8]})"

    return {
        "trial": trial_map,
        "sec6": sec6_map,
        "train_cnt": train_cnt_map,
        "disease": disease_map,
    }
