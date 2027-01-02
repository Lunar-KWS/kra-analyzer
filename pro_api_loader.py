from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from analyzer_core import fetch

def _fast_fetch_many(tasks, max_workers=6):
    if not tasks:
        return []
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = [ex.submit(fetch, p, q, 1, 4) for p, q in tasks]
        res = []
        for f in futures:
            try:
                d = f.result(timeout=6)
                if d:
                    res.extend(d)
            except Exception:
                pass
        return res

def load_all_pro_data(meet: str, rc_date_str: str) -> dict:
    dt_target = datetime.strptime(rc_date_str, "%Y%m%d")
    cutoff_45d = (dt_target - timedelta(days=45)).strftime("%Y%m%d")

    # 1. 주행심사 (최근 2개월, 1회 시도 / 4초 제한)
    trial_map = {}
    trial_meet = "3" if str(meet) == "4" else str(meet)
    months_2 = sorted(list(set((dt_target - timedelta(days=d)).strftime("%Y%m") for d in (0, 30))), reverse=True)
    ep = "/B551015/API336/jejuTrialResult_1" if trial_meet == "2" else "/B551015/API20_1/ridingTestResult_1"
    for x in _fast_fetch_many([(ep, f"pageNo=1&numOfRows=400&meet={trial_meet}&tr_month={ym}") for ym in months_2], max_workers=2):
        if not isinstance(x, dict):
            continue
        d_s = str(x.get("trainDate", "") or x.get("trDate", "") or x.get("rcDate", ""))
        if not d_s or d_s >= rc_date_str or str(x.get("passFlag", "")).strip() == "불합격":
            continue
        nm = str(x.get("hrName", "")).strip()
        hno = str(x.get("hrNo", "")).strip().lstrip("0")
        if nm and nm not in trial_map:
            trial_map[nm] = x
        if hno and hno not in trial_map:
            trial_map[hno] = x

    # 2. 일별훈련 (최근 7일, 1회 시도 / 4초 제한)
    train_tasks = [
        ("/B551015/API18_1/dailyTraining_1", f"pageNo=1&numOfRows=300&meet={meet}&tr_date={(dt_target - timedelta(days=i)).strftime('%Y%m%d')}")
        for i in range(1, 8)
    ]
    train_days = {}
    for x in _fast_fetch_many(train_tasks, max_workers=6):
        if not isinstance(x, dict):
            continue
        nm = str(x.get("hrName", "")).strip()
        d_s = str(x.get("trDate", "") or x.get("trainDate", "") or "").strip()
        if nm:
            train_days.setdefault(nm, set()).add(d_s if d_s else str(id(x)))
    train_cnt_map = {k: len(v) for k, v in train_days.items()}

    # 3. 질병 정보 (1회 시도 / 4초 제한)
    disease_map = {}
    for x in _fast_fetch_many([("/B551015/API33/horseDisease_1", f"pageNo=1&numOfRows=400&meet={meet}")], max_workers=1):
        if not isinstance(x, dict):
            continue
        d_s = str(x.get("trmtDate", "") or x.get("rcDate", "") or "")
        if cutoff_45d <= d_s < rc_date_str:
            nm = str(x.get("hrName", "")).strip()
            d_name = str(x.get("illName", "") or x.get("dsName", "") or "진료이력").strip()
            if nm:
                disease_map[nm] = f"{d_name}({d_s[4:6]}/{d_s[6:8]})"

    return {"trial": trial_map, "sec6": {}, "train_cnt": train_cnt_map, "disease": disease_map}
