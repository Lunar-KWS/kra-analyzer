from datetime import datetime

def _days_diff(d1_str, d2_str):
    try:
        d1 = datetime.strptime(str(d1_str)[:8], "%Y%m%d")
        d2 = datetime.strptime(str(d2_str)[:8], "%Y%m%d")
        return abs((d2 - d1).days)
    except Exception:
        return -1

def compute_upset_scores(horses, meet, today_track, top_jockeys, high_div_jockeys=None):
    top_jockeys = set(top_jockeys or [])
    high_div_jockeys = set(high_div_jockeys or [])
    today_wet = any(k in str(today_track) for k in ("다습", "포화", "불량"))
    today_dry = ("건조" in str(today_track))
    front_cnt = sum(1 for h in horses if h["is_front"])

    valid_g3s = sorted([h["avg_g3f"] for h in horses if 30.0 <= h["avg_g3f"] < 99.0])
    valid_g1s = sorted([h["avg_g1f"] for h in horses if 10.0 <= h["avg_g1f"] < 99.0])
    g3_top2 = valid_g3s[min(1, len(valid_g3s) - 1)] if valid_g3s else 37.8
    g3_top3 = valid_g3s[min(2, len(valid_g3s) - 1)] if valid_g3s else 38.0
    g1_top3 = valid_g1s[min(2, len(valid_g1s) - 1)] if valid_g1s else 13.4

    for h in horses:
        hist = h["hist"]
        if not hist or h.get("is_rookie"):
            h["upset_score"] = 0
            h["upset_reason"] = "-"
            continue

        last = hist[0]
        u_sc, u_rsn = 0, []
        no, jk, dist, budam = h["no"], h["jk"], h["dist"], h["budam"]
        avg_g3, avg_g1 = h["avg_g3f"], h["avg_g1f"]
        budam_diff = (budam - last["budam"]) if last["budam"] > 0 else 0.0

        # 1. 억울한 패배 보정 (늦발/방해/외곽사행 후 종반 탄력 유지)
        if last["ord"] >= 5 and last["s1f_ord"] >= 8 and (avg_g3 <= g3_top3 or avg_g1 <= g1_top3):
            u_sc += 15; u_rsn.append("늦발후종반탄력(+15)")
        elif (4 <= last["ord"] <= 7) and ((last.get("c4_ord", 0) - last.get("c3_ord", 0)) >= 3 or any(k in str(last.get("bigo", "")) for k in ("외곽", "사행", "방해", "진로", "늦발"))):
            u_sc += 12; u_rsn.append("외곽·방해손해극복(+12)")

        # 특정 거리 특화 또는 주력 거리 복귀
        same_d = [x for x in hist if x["dist"] == dist]
        other_d = [x for x in hist if x["dist"] != dist]
        if len(same_d) >= 2 and sum(1 for x in same_d if x["ord"] <= 3) >= 1 and (not other_d or sum(1 for x in other_d if x["ord"] <= 3) == 0):
            u_sc += 12; u_rsn.append(f"{dist}m단독특화마(+12)")
        elif last["ord"] >= 5 and (last["dist"] - dist) >= 200 and any(x["dist"] == dist and x["ord"] <= 3 for x in hist):
            u_sc += 10; u_rsn.append(f"주력거리복귀({last['dist']}→{dist}m:+10)")

        # 2. 조건 호전 (부중 5kg 이상 대폭 감량 / 외곽->내측 게이트 전환 / 장구 신규)
        if budam_diff <= -5.0:
            u_sc += 15; u_rsn.append(f"부중5kg↑대폭감량({budam_diff:.1f}kg:+15)")
        elif meet != "2" and budam_diff <= -4.0:
            u_sc += 12; u_rsn.append(f"감량효과({budam_diff:.1f}kg:+12)")

        if h["is_front"] and no <= 3 and any(x.get("no", 0) >= 8 for x in hist[:2]):
            u_sc += 10; u_rsn.append(f"외곽→인코스선점({no}번:+10)")

        cur_t, last_t = str(h.get("tool", "")), str(last.get("tool", ""))
        if any(k in cur_t for k in ("눈가면", "망사")) and not any(k in last_t for k in ("눈가면", "망사")):
            u_sc += 7; u_rsn.append("장구신규착용(+7)")

        # 3. 장기 휴양 복귀 후 체중 유지 또는 2전째 반등
        if len(hist) >= 2 and _days_diff(hist[1]["rcDate"], last["rcDate"]) >= 90 and last["ord"] >= 6:
            u_sc += 10; u_rsn.append("장기휴양복귀2전째반등(+10)")

        # 4. 기수 교체 및 최근 3개월 연식 3.0배 이상 고배당 복병 기수
        if (last["jk"] not in top_jockeys) and (jk in top_jockeys):
            u_sc += 15; u_rsn.append(f"상위기수전격교체({jk}:+15)")
        elif jk in high_div_jockeys:
            u_sc += 12; u_rsn.append(f"연식3.0↑고배당복병기수({jk}:+12)")

        # 5. 주로(함수율) 적성 (다습·포화 1~2초 단축 특화마)
        if today_wet and any(x["wet"] and x["ord"] <= 3 for x in hist):
            u_sc += 15; u_rsn.append("물주로스페셜리스트(+15)")
        elif today_dry and last.get("water_pct", 5.0) >= 12.0 and last["ord"] >= 5:
            u_sc += 8; u_rsn.append("건조주로회귀반등(+8)")

        # 6. 경주 페이스 반사이익 (선행 경합 속 월등한 G3F/G1F 추입 / 1700m 1번 단독선행)
        if not h["is_front"] and front_cnt >= 4 and (avg_g3 <= g3_top2 and avg_g1 <= g1_top3):
            u_sc += 14; u_rsn.append("선행경합월등뒷심추입(+14)")
        elif dist == 1700 and no == 1 and front_cnt == 1 and h["is_front"]:
            u_sc += 15; u_rsn.append("1700m1번단독선행특화(+15)")
        elif h["is_front"] and front_cnt == 1 and budam_diff <= 1.0:
            u_sc += 12; u_rsn.append("무경쟁단독선행(+12)")

        h["upset_score"] = u_sc
        h["upset_reason"] = ", ".join(u_rsn) if u_rsn else "-"
