import json

# KRA 공식 출전 번호별 기수 모자색 (1~16번)
CAP_STYLES = {
    1:  {"bg": "#FFFFFF", "bg2": None,      "fg": "#111111", "bd": "#333333"},
    2:  {"bg": "#FFEB00", "bg2": None,      "fg": "#111111", "bd": "#B5A600"},
    3:  {"bg": "#E61919", "bg2": None,      "fg": "#FFFFFF", "bd": "#990000"},
    4:  {"bg": "#1A1A1A", "bg2": None,      "fg": "#FFFFFF", "bd": "#000000"},
    5:  {"bg": "#0055CC", "bg2": None,      "fg": "#FFFFFF", "bd": "#003380"},
    6:  {"bg": "#1B9E2E", "bg2": None,      "fg": "#FFFFFF", "bd": "#0E661B"},
    7:  {"bg": "#8B1A1A", "bg2": None,      "fg": "#FFFFFF", "bd": "#550000"},
    8:  {"bg": "#FF77A9", "bg2": None,      "fg": "#FFFFFF", "bd": "#CC4477"},
    9:  {"bg": "#6A2C91", "bg2": None,      "fg": "#FFFFFF", "bd": "#421560"},
    10: {"bg": "#1CA3EC", "bg2": None,      "fg": "#FFFFFF", "bd": "#0C6FA6"},
    11: {"bg": "#FFFFFF", "bg2": "#1CA3EC", "fg": "#111111", "bd": "#0C6FA6"},
    12: {"bg": "#FFEB00", "bg2": "#1CA3EC", "fg": "#111111", "bd": "#0C6FA6"},
    13: {"bg": "#E61919", "bg2": "#1CA3EC", "fg": "#FFFFFF", "bd": "#990000"},
    14: {"bg": "#1A1A1A", "bg2": "#1CA3EC", "fg": "#FFFFFF", "bd": "#000000"},
    15: {"bg": "#0055CC", "bg2": "#FFFFFF", "fg": "#FFFFFF", "bd": "#003380"},
    16: {"bg": "#1B9E2E", "bg2": "#FFFFFF", "fg": "#FFFFFF", "bd": "#0E661B"},
}

def build_race_animation_html(horses, meet="1", target_dist=1200):
    dist = max(800, int(target_dist))
    steps = list(range(0, dist + 1, 100))
    if steps[-1] != dist:
        steps.append(dist)

    ranked = sorted(horses, key=lambda x: (-x["final_score"], x["no"]))
    rank_map = {h["no"]: idx for idx, h in enumerate(ranked)}
    n = max(1, len(horses))

    # 100m 지점별 각 마필의 누적 주행 거리(상대 위치) 계산
    sim_data = []
    for h in sorted(horses, key=lambda x: x["no"]):
        no = h["no"]
        hist = h.get("hist", [])
        s1 = h["adj_s1f"] if h.get("adj_s1f", 0) > 0 else (17.5 if meet == "2" else 14.5)
        g3 = h["avg_g3f"] if h.get("avg_g3f", 99) < 99 else (51.0 if meet == "2" else 38.8)
        g1 = h["avg_g1f"] if h.get("avg_g1f", 99) < 99 else (17.8 if meet == "2" else 13.8)
        c3s = [x["c3_ord"] for x in hist[:3] if x.get("c3_ord", 99) < 90]
        c3_ord = (sum(c3s) / len(c3s)) if c3s else (3.5 if h.get("is_front") else 7.5)

        # 정규화 속도 가중치 (작을수록 빠름)
        s1_base = 17.5 if meet == "2" else 14.3
        g3_base = 50.8 if meet == "2" else 38.5
        g1_base = 17.6 if meet == "2" else 13.6
        fin_rank = rank_map.get(no, n - 1)

        # 각 100m 스텝에서의 선두 대비 뒤처진 거리(m 환산, 0이 선두)
        gaps = []
        for m in steps:
            rem = dist - m
            if m == 0:
                gap = 0.0
            elif m <= 200:
                # 초반 S1F 반영
                ratio = m / 200.0
                gap = ((s1 - s1_base) * 8.0 + (no * 0.25)) * ratio
            elif rem > 600:
                # 중반 3코너 순위(c3_ord) 반영
                mid_ratio = (m - 200) / max(100, (dist - 800))
                early_g = (s1 - s1_base) * 8.0 + (no * 0.25)
                mid_g = (c3_ord - 1.0) * 2.2
                gap = early_g * (1 - mid_ratio) + mid_g * mid_ratio
            elif rem > 200:
                # G3F 구간 (600m -> 200m) 추입마 스퍼트 반영
                sp_ratio = (600 - rem) / 400.0
                mid_g = (c3_ord - 1.0) * 2.2
                g3_g = mid_g + (g3 - g3_base) * 4.5
                gap = mid_g * (1 - sp_ratio) + g3_g * sp_ratio
            else:
                # 마지막 200m G1F & 최종 종합점수 순위 수렴
                f_ratio = (200 - rem) / 200.0
                mid_g = (c3_ord - 1.0) * 2.2
                g3_g = mid_g + (g3 - g3_base) * 4.5
                final_g = fin_rank * 2.1 + (g1 - g1_base) * 2.0
                gap = g3_g * (1 - f_ratio) + final_g * f_ratio
            gaps.append(round(gap, 2))

        st_c = CAP_STYLES.get(no, CAP_STYLES[1])
        sim_data.append({
            "no": no, "name": h["name"], "gaps": gaps,
            "bg": st_c["bg"], "bg2": st_c["bg2"], "fg": st_c["fg"], "bd": st_c["bd"],
            "fin": fin_rank + 1
        })

    # 매 스텝마다 선두(min gap)를 0 기준으로 정렬
    for si in range(len(steps)):
        min_g = min(item["gaps"][si] for item in sim_data)
        for item in sim_data:
            item["gaps"][si] = round(item["gaps"][si] - min_g, 2)

    payload = json.dumps({"dist": dist, "steps": steps, "horses": sim_data}, ensure_ascii=False)

    return f'''<div style="border:1px solid #e0e0e0;border-radius:10px;background:#fff;padding:8px;font-family:sans-serif;">
      <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:6px;margin-bottom:6px;">
        <div style="display:flex;gap:5px;">
          <button id="btnPlay" onclick="togglePlay()" style="padding:5px 12px;font-size:12px;font-weight:bold;border:none;border-radius:6px;background:#ff4b4b;color:#fff;cursor:pointer;">▶ 재생</button>
          <button onclick="resetSim()" style="padding:5px 10px;font-size:12px;font-weight:bold;border:1px solid #ccc;border-radius:6px;background:#f8f9fa;cursor:pointer;">↺ 처음</button>
          <button id="btnSpd" onclick="cycleSpd()" style="padding:5px 10px;font-size:12px;font-weight:bold;border:1px solid #ccc;border-radius:6px;background:#f8f9fa;cursor:pointer;">1.0x</button>
        </div>
        <div id="distLabel" style="font-size:13px;font-weight:bold;color:#1b5e20;">출발 (0m / {dist}m)</div>
      </div>
      <input id="scrub" type="range" min="0" max="1000" value="0" style="width:100%;margin-bottom:6px;cursor:pointer;" oninput="onScrub(this.value)"/>
      <canvas id="raceCanvas" width="760" height="{max(260, len(sim_data)*26 + 55)}" style="width:100%;height:auto;display:block;border-radius:8px;background:#eef7ea;"></canvas>
      <script>
        const DATA = {payload};
        const cv = document.getElementById("raceCanvas"), ctx = cv.getContext("2d");
        let prog = 0, playing = false, spd = 1.0, lastTs = 0;

        function togglePlay() {{
          if (prog >= 1) prog = 0;
          playing = !playing;
          document.getElementById("btnPlay").innerText = playing ? "⏸ 정지" : "▶ 재생";
          if (playing) {{ lastTs = performance.now(); requestAnimationFrame(loop); }}
        }}
        function resetSim() {{
          playing = false; prog = 0;
          document.getElementById("btnPlay").innerText = "▶ 재생";
          document.getElementById("scrub").value = 0;
          drawFrame();
        }}
        function cycleSpd() {{
          spd = (spd === 1.0) ? 1.8 : ((spd === 1.8) ? 0.5 : 1.0);
          document.getElementById("btnSpd").innerText = spd.toFixed(1) + "x";
        }}
        function onScrub(v) {{
          playing = false;
          document.getElementById("btnPlay").innerText = "▶ 재생";
          prog = v / 1000;
          drawFrame();
        }}
        function loop(ts) {{
          if (!playing) return;
          const dt = (ts - lastTs) / 1000; lastTs = ts;
          prog = Math.min(1, prog + dt * 0.11 * spd);
          document.getElementById("scrub").value = Math.round(prog * 1000);
          drawFrame();
          if (prog < 1) requestAnimationFrame(loop);
          else {{ playing = false; document.getElementById("btnPlay").innerText = "▶ 다시보기"; }}
        }}

        function drawBadge(x, y, h) {{
          const w = 30, hh = 20, r = 5;
          ctx.save();
          ctx.beginPath();
          ctx.roundRect(x - w/2, y - hh/2, w, hh, r);
          ctx.clip();
          ctx.fillStyle = h.bg;
          ctx.fillRect(x - w/2, y - hh/2, w, hh);
          if (h.bg2) {{
            ctx.fillStyle = h.bg2;
            ctx.fillRect(x - w/2, y - hh/2, w/2, hh);
          }}
          ctx.restore();
          ctx.beginPath();
          ctx.roundRect(x - w/2, y - hh/2, w, hh, r);
          ctx.strokeStyle = h.bd;
          ctx.lineWidth = 1.8;
          ctx.stroke();
          ctx.fillStyle = h.bg2 ? "#111111" : h.fg;
          if (h.bg2) {{
            ctx.fillStyle = "#FFFFFF";
            ctx.beginPath(); ctx.arc(x, y, 7.5, 0, Math.PI*2); ctx.fill();
            ctx.fillStyle = "#111111";
          }}
          ctx.font = "bold 12px sans-serif";
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(String(h.no), x, y + 0.5);
        }}

        function drawFrame() {{
          const W = cv.width, H = cv.height;
          ctx.clearRect(0, 0, W, H);
          const padL = 45, padR = 55, trackW = W - padL - padR;
          const curDist = Math.round(prog * DATA.dist);
          document.getElementById("distLabel").innerText = (prog >= 1) ? `🏁 결승선 골인! (${{DATA.dist}}m)` : `주행 지점: ${{curDist}}m / ${{DATA.dist}}m`;

          // 잔디/모래 트랙 배경 및 100m 눈금선
          ctx.fillStyle = "#dcedc8";
          ctx.fillRect(padL, 28, trackW, H - 44);
          for (let m = 0; m <= DATA.dist; m += 100) {{
            const gx = padL + (m / DATA.dist) * trackW;
            ctx.strokeStyle = (m === DATA.dist) ? "#e53935" : "rgba(85,139,47,0.28)";
            ctx.lineWidth = (m === DATA.dist) ? 3 : 1;
            ctx.beginPath(); ctx.moveTo(gx, 28); ctx.lineTo(gx, H - 16); ctx.stroke();
            if (m % 200 === 0 || m === DATA.dist) {{
              ctx.fillStyle = (m === DATA.dist) ? "#d32f2f" : "#33691e";
              ctx.font = "bold 11px sans-serif";
              ctx.textAlign = "center";
              ctx.fillText(m === DATA.dist ? "GOAL" : m + "m", gx, 18);
            }}
          }}

          // 현재 진행 스텝 보간 계산
          const maxIdx = DATA.steps.length - 1;
          const fIdx = prog * maxIdx;
          const i0 = Math.floor(fIdx), i1 = Math.min(maxIdx, i0 + 1), t = fIdx - i0;

          const frameHorses = DATA.horses.map((h, idx) => {{
            const g = h.gaps[i0] * (1 - t) + h.gaps[i1] * t;
            return {{ ...h, curGap: g, lane: idx }};
          }});

          // 선두 기준 진행 X좌표 계산 (추월 시 앞뒤 위치 실시간 변동)
          const leaderX = padL + prog * trackW;
          const pxPerMeter = 6.2;

          frameHorses.forEach(h => {{
            const ly = 44 + h.lane * 25;
            ctx.strokeStyle = "rgba(255,255,255,0.65)";
            ctx.lineWidth = 1;
            ctx.beginPath(); ctx.moveTo(padL, ly); ctx.lineTo(padL + trackW, ly); ctx.stroke();

            const hx = Math.max(padL + 14, leaderX - h.curGap * pxPerMeter);
            drawBadge(hx, ly, h);
          }});
        }}
        drawFrame();
      </script>
    </div>'''
