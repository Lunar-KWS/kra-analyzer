def apply_extra_rules(h, horses, meet, today_track, top_jockeys, combo_pairs, jk_day_focus, mean_t):
    sc = 0.0
    rsn = []
    no, jk, tr, dist, budam, hist = h["no"], h["jk"], h.get("tr", ""), h["dist"], h["budam"], h["hist"]
    feat = h.get("feat", {})
    avg_s1, avg_g3, avg_g1 = h.get("adj_s1f", 0.0), h["avg_g3f"], h["avg_g1f"]
    today_wet = any(k in str(today_track) for k in ("다습", "포화", "불량"))
    front_cnt = sum(1 for x in horses if x["is_front"])
    s1f_fast_cut = 16.0 if meet == "2" else 13.9
    fast_s1f_cnt = sum(1 for x in horses if 0 < x.get("adj_s1f", 0.0) <= s1f_fast_cut)

    # ★ 핵심 1순위 변수: 경주 내 평균 S1F / G3F / G1F 상대 순위
    s1_list = sorted([x["adj_s1f"] for x in horses if 10.0 <= x.get("adj_s1f", 0.0) <= 20.0])
    g3_list = sorted([x["avg_g3f"] for x in horses if 30.0 <= x["avg_g3f"] < 99.0])
    g1_list = sorted([x["avg_g1f"] for x in horses if 10.0 <= x["avg_g1f"] < 99.0])

    s1_rank = (s1_list.index(avg_s1) + 1) if avg_s1 in s1_list else 99
    g3_rank = (g3_list.index(avg_g3) + 1) if avg_g3 in g3_list else 99
    g1_rank = (g1_list.index(avg_g1) + 1) if avg_g1 in g1_list else 99

    if s1_rank <= 5 and g3_rank == 1:
        bonus = 4.0 if (h["is_front"] and fast_s1f_cnt >= 5) else 9.0
        sc += bonus; rsn.append(f"★S1F({s1_rank}위)+G3F1위우승유력(+{int(bonus)})")
    elif s1_rank <= 5 and g3_rank <= 5 and g1_rank <= 5:
        sc += 6.0; rsn.append(f"★S1F({s1_rank}위)·G3F({g3_rank}위)·G1F({g1_rank}위)모두5위이내(+6)")
    elif meet != "2" and g3_rank <= 3 and g1_rank <= 2 and h.get("est_time", 999.0) <= mean_t:
        if front_cnt <= 2 and g1_rank == 1:
            sc += 5.5; rsn.append(f"★중반체력비축→직선G1F1위역전탄력(+5.5)")
        else:
            sc += 4.5; rsn.append(f"★종반추입탄력우수(G3F{g3_rank}위·G1F{g1_rank}위:+4.5)")
    elif meet != "2" and s1_rank > 5 and (14.0 <= avg_g1 < 99.0):
        pen = -3.0 if h.get("est_time", 999.0) <= mean_t else -10.0
        sc += pen; rsn.append(f"초반하위권(S1F{s1_rank}위)+G1F14초대({avg_g1}초:{int(pen)})")

    # ★ 중반 전개 패턴 분석 (비선행마: 중반 체력 비축 vs 중반 선입권 상승 조기 소모)
    if (not h["is_front"]) and hist and not h.get("is_rookie"):
        move_diffs = [
            (x["s1f_ord"] - x["c3_ord"])
            for x in hist[:3]
            if x.get("s1f_ord", 99) < 90 and x.get("c3_ord", 99) < 90 and x["s1f_ord"] >= 6
        ]
        c3_avg_hist = sum(x["c3_ord"] for x in hist[:3] if x.get("c3_ord", 99) < 90) / max(1, sum(1 for x in hist[:3] if x.get("c3_ord", 99) < 90))
        if move_diffs:
            avg_mid_move = sum(move_diffs) / len(move_diffs)
            if avg_mid_move >= 3.0 or c3_avg_hist <= 4.5:
                # 초반 후미에서 중반에 선입권(3~4위권)까지 치고 올라오며 체력을 소모 -> 막판 G1F 힘 소진
                pen_mv = -6.0 if g1_rank >= 4 else -4.0
                sc += pen_mv
                rsn.append(f"중반선입상승조기소모(S1F→3C +{avg_mid_move:.1f}계단:{pen_mv:.1f})")
            elif avg_mid_move <= 1.0 and g1_rank <= 2 and h.get("est_time", 999.0) <= mean_t:
                # 중반에 무리하지 않고 대열 뒤에서 체력을 아꼈다가 4코너 이후 막판에 힘을 쓰는 패턴
                sc += 4.5
                rsn.append(f"중반체력비축→막판G1F({g1_rank}위)스퍼트(+4.5)")


    if fast_s1f_cnt >= 5 and (not h["is_front"]) and g3_rank <= 3:
        sc += 4.0; rsn.append("선행경합뒷심추입반사이익(+4)")


    if dist == 1700 and no == 1 and front_cnt == 1 and h["is_front"]:
        sc += 12.0; rsn.append("1700m_1번단독선행특화(+12)")

    if (tr, jk) in combo_pairs:
        sc += 3.0; rsn.append(f"조교사·기수황금콤비({tr}+{jk}:+3)")
    if (jk, h["name"]) in jk_day_focus:
        sc += 4.0; rsn.append(f"기수당일주력승부마({jk}:+4)")

    if h.get("age", 9) <= 3 and feat.get("trend_slope", 0.0) <= -0.35:
        sc += 4.0; rsn.append(f"3세이하성장기록단축({feat['trend_slope']}:+4)")

    if hist and not h.get("is_rookie"):
        last = hist[0]
        if last["budam"] > 0 and (budam - last["budam"]) <= -5.0:
            sc += 6.0; rsn.append(f"부중{budam - last['budam']:.1f}kg대폭감량(+6)")
        if h["is_front"] and no <= 3 and any(x.get("no", 0) >= 8 for x in hist[:2]):
            sc += 3.0; rsn.append(f"외곽→내측게이트선점({no}번:+3)")

        # 특정 거리 특화 (실제 3착 이내 입상 전력이 있을 때만 +3점 부여)
        same_d = [x for x in hist if x["dist"] == dist and x["conv_t"] > 0]
        other_d = [x for x in hist if x["dist"] != dist and x["conv_t"] > 0]
        if len(same_d) >= 2 and sum(1 for x in same_d if x["ord"] <= 3) >= 1:
            same_avg = sum(x["conv_t"] for x in same_d) / len(same_d)
            other_avg = (sum(x["conv_t"] for x in other_d) / len(other_d)) if other_d else same_avg
            if (other_avg - same_avg) >= 1.0 or (other_d and sum(1 for x in other_d if x["ord"] <= 3) == 0):
                sc += 3.0; rsn.append(f"{dist}m특화거리강세(+3)")

        # 습윤주로 1.2초 이상 단축 + 실제 물주로 입상 전력이 있을 때만 +3점
        wet_t = [x["rt"] for x in hist if x["wet"] and x["dist"] == dist and x["rt"] > 0]
        dry_t = [x["rt"] for x in hist if not x["wet"] and x["dist"] == dist and x["rt"] > 0]
        if today_wet and wet_t and dry_t and ((sum(dry_t)/len(dry_t)) - (sum(wet_t)/len(wet_t))) >= 1.2 and any(x["wet"] and x["ord"] <= 3 for x in hist):
            sc += 3.0; rsn.append("습윤주로1.2초↑단축특화(+3)")

    # 4. 일별훈련 상세정보(API18_1) 기반 조교일수 반영 (승급전 5일 미만 감점 / 장기휴양 10일↑ 가점)
    tr_days = h.get("train_days", -1)
    if tr_days >= 0 and hist and not h.get("is_rookie"):
        last = hist[0]
        cur_g = int(''.join(filter(str.isdigit, str(h.get("rank", "")))) or 99)
        last_g = int(''.join(filter(str.isdigit, str(last.get("rank", "")))) or 99)
        if cur_g < 90 and last_g < 90 and cur_g < last_g and tr_days < 5:
            sc -= 4.0; rsn.append(f"승급전조교부족({tr_days}일:-4)")
        elif tr_days >= 10:
            sc += 3.0; rsn.append(f"집중조교충실({tr_days}일:+3)")

    # 5. 마필 질병 정보(API33) 최근 45일 이내 진료 이력 감점
    dis_info = h.get("disease_info", "")
    if dis_info:
        sc -= 5.0; rsn.append(f"⚠️최근질병진료({dis_info}:-5)")

    # 6. 경마장별 실제 트랙 제원 기반 초반 자리잡기 & 4코너 외곽 거리 손실(m) 계산
    TRACK_FIRST_CORNER = {
        ("1", 1000): 130, ("1", 1200): 330, ("1", 1300): 430, ("1", 1400): 530,
        ("1", 1600): 200, ("1", 1700): 300, ("1", 1800): 400, ("1", 1900): 500, ("1", 2000): 500, ("1", 2300): 500,
        ("3", 1000): 180, ("3", 1200): 250, ("3", 1300): 350, ("3", 1400): 450,
        ("3", 1500): 550, ("3", 1600): 650, ("3", 1800): 250, ("3", 2000): 350, ("3", 2200): 400,
        ("2", 800): 150,  ("2", 900): 220,  ("2", 1000): 300, ("2", 1110): 380,
        ("2", 1200): 450, ("2", 1400): 200, ("2", 1610): 300, ("2", 1700): 380, ("2", 1800): 450,
    }
    if s1_list and 10.0 <= avg_s1 <= 20.0:
        first_c_dist = TRACK_FIRST_CORNER.get((str(meet), dist), 300)
        req_gap = 0.15 if first_c_dist <= 200 else (0.10 if first_c_dist <= 350 else 0.06)
        m_per_lane = 9.4 if dist >= 1600 else 4.7

        block_cnt = sum(
            1 for x in horses
            if x["no"] < h["no"] and 10.0 <= x.get("adj_s1f", 0.0) <= 20.0
            and (avg_s1 - x["adj_s1f"]) > -req_gap
            and abs(x["adj_s1f"] - avg_s1) < (req_gap + 0.08)
        )
        outer_slower = sum(
            1 for x in horses
            if x["no"] > h["no"] and 10.0 <= x.get("adj_s1f", 0.0) <= 20.0
            and (x["adj_s1f"] - avg_s1) >= req_gap
        )

        extra_meters = round(block_cnt * m_per_lane, 1)
        h["lane_num"] = min(4, block_cnt + 1)
        h["extra_m"] = extra_meters
        if h["no"] <= 3 and block_cnt == 0 and outer_slower >= 2 and first_c_dist <= 250:
            sc += 2.0
            rsn.append(f"1열최내측선점(코너{first_c_dist}m:+2.0)")
        elif extra_meters >= 18.0 and h["no"] >= 7 and str(meet) != "3":
            sc -= 2.0
            rsn.append(f"{block_cnt+1}열외곽손실(+{extra_meters}m:-2.0)")
        elif s1_rank >= 9 and h["lane_num"] >= 3 and g1_rank > 1 and meet != "2":
            sc -= 2.5
            rsn.append(f"후미자리잡기+4코너외곽선회(-2.5)")

    return sc, rsn
