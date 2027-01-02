import re, math
from datetime import datetime
from time_converter import summarize_horse_features
from upset_engine import compute_upset_scores
from rules_extra import apply_extra_rules

_RE_DIGITS = re.compile(r"(\d+)")
_RE_WG_DIFF = re.compile(r"\(([+-]?\d+)\)")

def parse_grade_num(rank_str):
    m = _RE_DIGITS.search(str(rank_str or ""))
    return int(m.group(1)) if m else 99

def parse_weight_diff(wg_str):
    m = _RE_WG_DIFF.search(str(wg_str or ""))
    return int(m.group(1)) if m else 0

def calc_days_diff(d1_str, d2_dt):
    try:
        d1 = datetime.strptime(str(d1_str)[:8], "%Y%m%d")
        return abs((d2_dt - d1).days)
    except Exception:
        return -1

def calibrated_normal_score(val, mean, std) -> float:
    if std is None or std <= 0.05:
        return 78.0
    z = (mean - val) / std
    prob = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
    return round(65.0 + prob * 27.0, 1)

def evaluate_race(horses, meet, today_track, rc_date_str, top_jockeys=None, top_trainers=None, combo_pairs=None, high_div_jockeys=None, jk_day_focus=None):
    if not horses:
        return
    top_jockeys = set(top_jockeys or [])
    top_trainers = set(top_trainers or [])
    combo_pairs = set(combo_pairs or [])
    jk_day_focus = set(jk_day_focus or [])
    today_wet = any(k in str(today_track) for k in ("다습", "포화", "불량"))
    rc_dist = horses[0]["dist"]
    rc_dt = datetime.strptime(str(rc_date_str)[:8], "%Y%m%d")

    mid_speeds = []
    for h in horses:
        s1, g3 = h.get("avg_s1f", 0.0), (h["avg_g3f"] if h["avg_g3f"] < 99.0 else 0.0)
        if s1 > 0 and g3 > 0:
            for x in h["hist"]:
                if x["dist"] >= 1000 and x["rt"] > 0 and (x["dist"] - 800) > 0:
                    mid_t = x["rt"] - (s1 + g3)
                    if mid_t > 0:
                        mid_speeds.append(mid_t / ((x["dist"] - 800) / 100.0))
    avg_mid_per_100m = (sum(mid_speeds) / len(mid_speeds)) if mid_speeds else 6.4

    for h in horses:
        hist, no = h["hist"], h["no"]
        is_rookie = (h["cnt_t"] == 0)
        h["is_rookie"] = is_rookie

        if meet == "2":
            s1 = h.get("avg_s1f", 0.0) if h.get("avg_s1f", 0.0) >= 15.0 else 17.5
            g3 = h["avg_g3f"] if (42.0 <= h["avg_g3f"] < 99.0) else 50.8
            g1 = h["avg_g1f"] if (14.0 <= h["avg_g1f"] < 99.0) else 17.6
            trial_bonus_sec = 1.5 if is_rookie else 0.0
        else:
            s1 = h.get("avg_s1f", 14.2) if h.get("avg_s1f", 0) > 0 else 14.2
            g3 = h["avg_g3f"] if h["avg_g3f"] < 99.0 else 38.5
            g1 = h["avg_g1f"] if h["avg_g1f"] < 99.0 else 13.5
            trial_bonus_sec = 0.0
            if is_rookie:
                if s1 <= 14.5: s1 = 13.8
                if g1 <= 13.3: trial_bonus_sec -= 0.5
                trial_bonus_sec += 1.3

        feat = summarize_horse_features(hist)
        h["feat"] = feat

        if feat["recent3_conv"] > 0 and not is_rookie:
            est_time = (feat["recent3_conv"] * 0.75) + (feat["all10_conv"] * 0.25)
            h["time_src"] = "±400m환산가중평균"
        else:
            rem_dist = max(0, rc_dist - 800)
            est_time = s1 + g3 + ((rem_dist / 100.0) * avg_mid_per_100m)
            if meet == "4": est_time += 2.0
            h["time_src"] = "제주신마구간환산(+1.5초)" if (is_rookie and meet == "2") else ("신마구간환산(+1.3초)" if is_rookie else "구간환산")

        est_time += trial_bonus_sec
        if rc_dist in (1700, 1800): est_time += 0.4
        if rc_dist in (1200, 1700) and no <= 5: est_time -= 0.5
        if rc_dist == 1700 and no <= 5 and h["is_front"]: est_time -= 1.0
        if any("대상" in str(x.get("rcName", "")) or "특별" in str(x.get("rcName", "")) for x in hist): est_time -= 0.4

        h["est_time"] = round(est_time, 2)
        h["adj_s1f"] = round(s1, 1)

    all_est = [h["est_time"] for h in horses if h["est_time"] > 0]
    mean_t = sum(all_est) / len(all_est) if all_est else 75.0
    std_t = math.sqrt(sum((t - mean_t) ** 2 for t in all_est) / len(all_est)) if len(all_est) > 1 else 1.0

    s1f_fast_cut = 16.0 if meet == "2" else 13.9
    front_cnt = sum(1 for h in horses if h["is_front"])
    fast_s1f_cnt = sum(1 for h in horses if 0 < h["adj_s1f"] <= s1f_fast_cut)

    valid_s1s = sorted([h["adj_s1f"] for h in horses if 10.0 <= h["adj_s1f"] <= 20.0])
    valid_g3s = sorted([h["avg_g3f"] for h in horses if 30.0 <= h["avg_g3f"] < 99.0])
    valid_g1s = sorted([h["avg_g1f"] for h in horses if 10.0 <= h["avg_g1f"] < 99.0])
    g3_top2 = valid_g3s[min(1, len(valid_g3s) - 1)] if valid_g3s else 37.8
    g1_top2 = valid_g1s[min(1, len(valid_g1s) - 1)] if valid_g1s else 13.3

    tr_counts = {}
    for h in horses:
        tr = h.get("tr", "")
        if tr: tr_counts[tr] = tr_counts.get(tr, 0) + 1

    # 경주 공통 컨텍스트 1회 사전 계산 후 rules_extra에 전달 (중복 루프 제거)
    race_ctx = {
        "today_wet": today_wet, "front_cnt": front_cnt, "fast_s1f_cnt": fast_s1f_cnt,
        "s1_list": valid_s1s, "g3_list": valid_g3s, "g1_list": valid_g1s,
        "top_jockeys": top_jockeys, "combo_pairs": combo_pairs,
        "jk_day_focus": jk_day_focus, "mean_t": mean_t,
    }

    for h in horses:
        base_sc = calibrated_normal_score(h["est_time"], mean_t, std_t)
        sc = base_sc
        rsn = [f"기본({base_sc}점/{h['time_src']}:{h['est_time']}초)"]
        no, jk, tr, dist, budam, hist = h["no"], h["jk"], h.get("tr", ""), h["dist"], h["budam"], h["hist"]
        avg_g3, avg_g1 = h["avg_g3f"], h["avg_g1f"]

        if h["is_front"]:
            if front_cnt == 1 and not (dist == 1700 and no == 1): sc += 8.0; rsn.append("나홀로단독선행버티기(+8)")
            elif fast_s1f_cnt >= 5 and h["adj_s1f"] <= s1f_fast_cut: sc -= 8.0; rsn.append("선행5두↑경합무너짐(-8)")
            else: sc += 3.0; rsn.append("초반선두권선행(+3)")
        elif (front_cnt >= 4 or fast_s1f_cnt >= 4) and (avg_g3 <= g3_top2 and avg_g1 <= g1_top2):
            sc += 5.0; rsn.append("선행경합월등뒷심추입(+5)")

        if dist == 1700 and 30.0 <= avg_g3 <= 38.0: sc += 6.0; rsn.append(f"1700m_G3F38초이내({avg_g3}:+6)")

        if meet == "2" and 10.0 <= avg_g1 < 99.0:
            if avg_g1 <= 14.5: sc += 6.0; rsn.append(f"제주막판G1F강세({avg_g1}초:+6)")
            elif avg_g1 >= 16.5: sc -= 6.0; rsn.append(f"제주막판G1F탄력저하({avg_g1}초:-6)")

        if tr in top_trainers and jk in top_jockeys: sc += 4.0; rsn.append(f"TOP5마방({tr})+TOP5기수승부(+4)")
        elif tr_counts.get(tr, 0) >= 2 and jk in top_jockeys: sc += 3.0; rsn.append(f"다두출주마방({tr})주력기용(+3)")

        cur_tool = str(h.get("tool", ""))
        if hist and ("눈가면" in cur_tool) and ("눈가면" not in str(hist[0].get("tool", ""))):
            sc += 3.0; rsn.append("눈가면신규착용집중력(+3)")

        if hist and not h["is_rookie"]:
            last = hist[0]
            days_gap = calc_days_diff(last["rcDate"], rc_dt)
            wg_diff = parse_weight_diff(h.get("wg_hr", ""))
            if wg_diff == 0 and h.get("wg_val", 0) > 0 and last.get("wg_val", 0) > 0: wg_diff = h["wg_val"] - last["wg_val"]

            if days_gap >= 90: sc -= 6.0; rsn.append(f"90일↑장기휴양복귀({days_gap}일:-6)")
            elif 21 <= days_gap <= 35: sc += 2.0; rsn.append(f"최적출주주기({days_gap}일:+2)")
            elif 0 < days_gap <= 14: sc -= 4.0; rsn.append(f"2주연속강행군({days_gap}일:-4)")

            if abs(wg_diff) >= 10: sc -= 4.0; rsn.append(f"마체중급변({wg_diff:+d}kg:-4)")
            budam_cut = 3.0 if meet == "2" else 5.0
            if last["budam"] > 0 and (budam - last["budam"]) >= budam_cut: sc -= 5.0; rsn.append(f"부중+{budam - last['budam']:.1f}kg증가(-5)")

            if last["ord"] <= 3: sc += 6.0; rsn.append(f"직전실전입상검증({last['ord']}착:+6)")
            elif any(x["dist"] == dist and x["ord"] <= 3 for x in hist): sc += 4.0; rsn.append(f"{dist}m실전입상검증(+4)")

            cur_g, last_g = parse_grade_num(h.get("rank", "")), parse_grade_num(last.get("rank", ""))
            if cur_g < 90 and last_g < 90 and cur_g < last_g:
                if last["dist"] > 0 and dist > last["dist"]: sc -= 5.0; rsn.append(f"승급전+거리연장({last['dist']}→{dist}m:-5)")
                else: sc -= 2.0; rsn.append("승급전첫도전(-2)")

            bigo = str(last.get("bigo", ""))
            has_bigo = any(k in bigo for k in ("방해", "진로", "기댐", "충돌", "접촉", "늦발", "사행", "외곽")) and (last["ord"] >= 4)
            mid_jam = (last["s1f_ord"] <= 4 and max(last.get("c3_ord", 0), last.get("c4_ord", 0)) >= 8 and last["ord"] >= 4)
            if has_bigo or mid_jam: sc += 4.0; rsn.append(f"직전불운손해반등({'비고:'+bigo if has_bigo else '중반진로방해'}:+4)")

            last_moist = last.get("water_pct", 5.0)
            if last["ord"] <= 3 and last_moist >= 10.0 and not today_wet: sc -= 6.0; rsn.append(f"직전함수율{int(last_moist)}%입상후건조불리(-6)")

            if any(x["ord"] <= 3 and x["jk"] in top_jockeys for x in hist[:3]) and (jk not in top_jockeys): sc -= 5.0; rsn.append(f"연승TOP5기수→하향교체({jk}:-5)")
            elif (last["jk"] not in top_jockeys) and (jk in top_jockeys): sc += 6.0; rsn.append(f"연승TOP5기수신규기승({jk}:+6)")

        elif h["is_rookie"] and jk in top_jockeys: sc += 2.0; rsn.append(f"신마+연승TOP5기수기승({jk}:+2)")

        is_dist_cut = (hist and hist[0]["dist"] > dist)
        if meet != "2" and h["is_front"] and (15.3 <= avg_g1 < 99.0) and (h["est_time"] > mean_t) and not is_dist_cut:
            sc -= 30.0; rsn.append(f"⚠️입상제외대상(선두+G1F평균{avg_g1}초)")

        ex_sc, ex_rsn = apply_extra_rules(h, horses, meet, race_ctx)
        sc += ex_sc
        rsn.extend(ex_rsn)

        h["final_score"] = round(sc, 1)
        h["reason_str"] = " / ".join(rsn)

    compute_upset_scores(horses, meet, today_track, top_jockeys, high_div_jockeys=high_div_jockeys)
