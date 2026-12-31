import json

# KRA 공식 출전 번호별 기수 모자·복장 색상 (1~16번)
CAP_STYLES = {
    1:  {"bg": "#FFFFFF", "bg2": None,      "fg": "#111111", "bd": "#333333"},
    2:  {"bg": "#FFEB00", "bg2": None,      "fg": "#111111", "bd": "#B5A600"},
    3:  {"bg": "#E61919", "bg2": None,      "fg": "#FFFFFF", "bd": "#990000"},
    4:  {"bg": "#222222", "bg2": None,      "fg": "#FFFFFF", "bd": "#000000"},
    5:  {"bg": "#0055CC", "bg2": None,      "fg": "#FFFFFF", "bd": "#003380"},
    6:  {"bg": "#1B9E2E", "bg2": None,      "fg": "#FFFFFF", "bd": "#0E661B"},
    7:  {"bg": "#8B1A1A", "bg2": None,      "fg": "#FFFFFF", "bd": "#550000"},
    8:  {"bg": "#FF77A9", "bg2": None,      "fg": "#FFFFFF", "bd": "#CC4477"},
    9:  {"bg": "#6A2C91", "bg2": None,      "fg": "#FFFFFF", "bd": "#421560"},
    10: {"bg": "#1CA3EC", "bg2": None,      "fg": "#FFFFFF", "bd": "#0C6FA6"},
    11: {"bg": "#FFFFFF", "bg2": "#1CA3EC", "fg": "#111111", "bd": "#0C6FA6"},
    12: {"bg": "#FFEB00", "bg2": "#1CA3EC", "fg": "#111111", "bd": "#0C6FA6"},
    13: {"bg": "#E61919", "bg2": "#1CA3EC", "fg": "#FFFFFF", "bd": "#990000"},
    14: {"bg": "#222222", "bg2": "#1CA3EC", "fg": "#FFFFFF", "bd": "#000000"},
    15: {"bg": "#0055CC", "bg2": "#FFFFFF", "fg": "#FFFFFF", "bd": "#003380"},
    16: {"bg": "#1B9E2E", "bg2": "#FFFFFF", "fg": "#FFFFFF", "bd": "#0E661B"},
}

def build_race_animation_html(horses, meet="1", target_dist=1200):
    dist = max(800, int(target_dist))
    steps = list(range(0, dist + 1, 50))
    if steps[-1] != dist:
        steps.append(dist)

    ranked = sorted(horses, key=lambda x: (-x["final_score"], x["no"]))
    rank_map = {h["no"]: idx for idx, h in enumerate(ranked)}
    n = max(1, len(horses))

    sim_data = []
    for h in sorted(horses, key=lambda x: x["no"]):
        no = h["no"]
        hist = h.get("hist", [])
        s1 = h["adj_s1f"] if h.get("adj_s1f", 0) > 0 else (17.5 if meet == "2" else 14.5)
        g3 = h["avg_g3f"] if h.get("avg_g3f", 99) < 99 else (51.0 if meet == "2" else 38.8)
        g1 = h["avg_g1f"] if h.get("avg_g1f", 99) < 99 else (17.8 if meet == "2" else 13.8)
        c3s = [x["c3_ord"] for x in hist[:3] if x.get("c3_ord", 99) < 90]
        c3_ord = (sum(c3s) / len(c3s)) if c3s else (3.5 if h.get("is_front") else 7.5)

        s1_base = 17.5 if meet == "2" else 14.3
        g3_base = 50.8 if meet == "2" else 38.5
        g1_base = 17.6 if meet == "2" else 13.6
        fin_rank = rank_map.get(no, n - 1)

        gaps = []
        for m in steps:
            rem = dist - m
            if m == 0:
                gap = 0.0
            elif m <= 200:
                # 초반 S1F 순발력 차이 확대 (선행마 치고 나감)
                gap = ((s1 - s1_base) * 24.0 + (no * 0.6)) * (m / 200.0)
            elif rem > 600:
                # 중반 3코너 순위(c3_ord) 반영
                mid_ratio = (m - 200) / max(100, (dist - 800))
                early_g = (s1 - s1_base) * 24.0 + (no * 0.6)
                mid_g = (c3_ord - 1.0) * 5.5
                gap = early_g * (1 - mid_ratio) + mid_g * mid_ratio
            elif rem > 200:
                # G3F 구간 (600m -> 200m) 추입마 스퍼트 시작
                sp_ratio = (600 - rem) / 400.0
                mid_g = (c3_ord - 1.0) * 5.5
                g3_g = mid_g + (g3 - g3_base) * 14.0
                gap = mid_g * (1 - sp_ratio) + g3_g * sp_ratio
            else:
                # 마지막 200m G1F & 최종 예상순위 수렴 (확연한 착차 표현)
                f_ratio = (200 - rem) / 200.0
                mid_g = (c3_ord - 1.0) * 5.5
                g3_g = mid_g + (g3 - g3_base) * 14.0
                final_g = fin_rank * 5.2 + (g1 - g1_base) * 6.0
                gap = g3_g * (1 - f_ratio) + final_g * f_ratio
            gaps.append(round(gap, 2))


        st_c = CAP_STYLES.get(no, CAP_STYLES[1])
        sim_data.append({"no": no, "lane": h.get("lane_num", 1), "gaps": gaps, "bg": st_c["bg"], "bg2": st_c["bg2"], "fg": st_c["fg"], "bd": st_c["bd"]})


    for si in range(len(steps)):
        min_g = min(item["gaps"][si] for item in sim_data)
        for item in sim_data:
            item["gaps"][si] = round(item["gaps"][si] - min_g, 2)

    payload = json.dumps({"dist": dist, "meet": str(meet), "steps": steps, "horses": sim_data}, ensure_ascii=False)
    canvas_h = 460


    return f'''<div style="border:1px solid #e0e0e0;border-radius:10px;background:#fff;padding:8px;font-family:sans-serif;">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:6px;">
        <div style="display:flex;gap:5px;">
          <button id="btnPlay" onclick="togglePlay()" style="padding:5px 12px;font-size:12px;font-weight:bold;border:none;border-radius:6px;background:#ff4b4b;color:#fff;cursor:pointer;">▶ 재생</button>
          <button onclick="resetSim()" style="padding:5px 10px;font-size:12px;font-weight:bold;border:1px solid #ccc;border-radius:6px;background:#f8f9fa;cursor:pointer;">↺ 처음</button>
          <button id="btnSpd" onclick="cycleSpd()" style="padding:5px 10px;font-size:12px;font-weight:bold;border:1px solid #ccc;border-radius:6px;background:#f8f9fa;cursor:pointer;">1.0x</button>
          <button id="btnFull" onclick="openFullAnim()" style="padding:5px 10px;font-size:12px;font-weight:bold;border:none;border-radius:6px;background:#1976d2;color:#fff;cursor:pointer;">⛶ 전체화면</button>
        </div>
        <div id="distLabel" style="font-size:13px;font-weight:bold;color:#1b5e20;">출발 (0m / {dist}m)</div>
      </div>
      <input id="scrub" type="range" min="0" max="1000" value="0" style="width:100%;margin-bottom:6px;cursor:pointer;" oninput="onScrub(this.value)"/>
      <canvas id="raceCanvas" width="800" height="{canvas_h}" style="width:100%;height:auto;display:block;border-radius:8px;background:#eef7ea;"></canvas>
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
          playing = false; document.getElementById("btnPlay").innerText = "▶ 재생";
          prog = v / 1000; drawFrame();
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

        function drawHorseAndJockey(x, y, h, phase) {{
          ctx.save();
          const bob = playing ? Math.sin(phase) * 2.2 : 0;
          ctx.translate(x, y + bob);
          const legA = playing ? Math.sin(phase) * 0.55 : 0.35;
          const legB = playing ? Math.sin(phase + Math.PI) * 0.55 : -0.25;

          // 1. 경주마 다리 4개 (질주 모션)
          ctx.strokeStyle = "#3E2215"; ctx.lineWidth = 3.2; ctx.lineCap = "round";
          // 뒷다리 2개
          ctx.beginPath(); ctx.moveTo(-14, 3); ctx.lineTo(-19 + legA*8, 12); ctx.lineTo(-24 + legA*11, 18); ctx.stroke();
          ctx.beginPath(); ctx.moveTo(-12, 3); ctx.lineTo(-15 + legB*8, 12); ctx.lineTo(-18 + legB*11, 18); ctx.stroke();
          // 앞다리 2개
          ctx.beginPath(); ctx.moveTo(11, 3); ctx.lineTo(17 + legB*9, 11); ctx.lineTo(23 + legB*12, 17); ctx.stroke();
          ctx.beginPath(); ctx.moveTo(13, 3); ctx.lineTo(15 + legA*9, 11); ctx.lineTo(19 + legA*12, 17); ctx.stroke();

          // 2. 경주마 꼬리 & 몸통 & 목·머리
          ctx.fillStyle = "#2A150D";
          ctx.beginPath(); ctx.moveTo(-16, -2); ctx.quadraticCurveTo(-27, -5 + bob, -29, 3); ctx.quadraticCurveTo(-22, 2, -16, 1); ctx.fill();
          ctx.fillStyle = "#4A2818";
          ctx.beginPath(); ctx.ellipse(0, 0, 16, 6.5, 0, 0, Math.PI * 2); ctx.fill();
          // 목과 머리
          ctx.beginPath(); ctx.moveTo(11, -3); ctx.lineTo(21, -13); ctx.lineTo(27, -8); ctx.lineTo(25, -4); ctx.lineTo(15, 2); ctx.closePath(); ctx.fill();

          // 3. 기수 전신 복장 먼저 그리기 (바지 + 부츠 + 상의 + 팔 + 모자)
          const c1 = h.bg, c2 = h.bg2 || h.bg;
          ctx.strokeStyle = c2; ctx.lineWidth = 4.2;
          ctx.beginPath(); ctx.moveTo(-3, -6); ctx.lineTo(3, -3); ctx.lineTo(1, 5); ctx.stroke();
          ctx.strokeStyle = "#111"; ctx.lineWidth = 3;
          ctx.beginPath(); ctx.moveTo(1, 4); ctx.lineTo(0, 9); ctx.stroke();
          ctx.fillStyle = c1; ctx.strokeStyle = h.bd; ctx.lineWidth = 1.2;
          ctx.beginPath(); ctx.ellipse(1, -11, 7.5, 4.5, -0.25, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
          ctx.strokeStyle = c2; ctx.lineWidth = 3.2;
          ctx.beginPath(); ctx.moveTo(3, -11); ctx.lineTo(10, -7); ctx.lineTo(15, -7); ctx.stroke();
          ctx.fillStyle = "#F5CBA7";
          ctx.beginPath(); ctx.arc(10, -14, 3.3, 0, Math.PI * 2); ctx.fill();
          ctx.fillStyle = c1; ctx.strokeStyle = h.bd; ctx.lineWidth = 1.2;
          ctx.beginPath(); ctx.arc(10, -15.2, 4.2, Math.PI, 0); ctx.fill(); ctx.stroke();
          ctx.beginPath(); ctx.moveTo(10, -15); ctx.lineTo(16.5, -14.2); ctx.stroke();

          // 4. 안장(새들클로스) + 마번 숫자를 맨 마지막(최상단 레이어)에 그려 가림 방지
          ctx.fillStyle = "#FFF59D"; ctx.strokeStyle = "#222222"; ctx.lineWidth = 1.5;
          ctx.beginPath(); ctx.roundRect(-13, -7, 25, 18, 3); ctx.fill(); ctx.stroke();
          ctx.fillStyle = "#111111"; ctx.font = "bold 17px sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
          ctx.fillText(String(h.no), -0.5, 2.2);
          ctx.restore();
        }}


        function drawFrame() {{
          const W = cv.width, H = cv.height;
          ctx.clearRect(0, 0, W, H);
          const padL = 45, padR = 55, trackW = W - padL - padR;
          const curDist = Math.round(prog * DATA.dist);
          const lbl = document.getElementById("distLabel");
          lbl.innerText = (prog >= 1) ? ("결승선 골인! (" + DATA.dist + "m)") : ("주행 지점: " + curDist + "m / " + DATA.dist + "m");

          ctx.fillStyle = "#dcedc8";
          ctx.fillRect(padL, 28, trackW, H - 44);
          for (let m = 0; m <= DATA.dist; m += 50) {{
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

          const maxIdx = DATA.steps.length - 1;
          const fIdx = prog * maxIdx;
          const i0 = Math.floor(fIdx), i1 = Math.min(maxIdx, i0 + 1), t = fIdx - i0;
          const leaderX = padL + prog * trackW;
          const pxPerMeter = 6.2;

        const stepDist = (DATA.dist / maxIdx);
        const curM = prog * DATA.dist;
        DATA.horses.forEach((h, idx) => {{
          const g0 = h.gaps[i0], g1 = h.gaps[i1];
          const m0 = i0 * stepDist, m1 = i1 * stepDist;
          const d0 = Math.max(0, m0 - g0 * 3.8);
          const d1 = Math.max(d0 + 2, m1 - g1 * 3.8);
          const curHorseM = d0 + (d1 - d0) * t;
          const ly = 50 + idx * 33;
          ctx.strokeStyle = "rgba(255,255,255,0.65)";
          ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(padL, ly + 14); ctx.lineTo(padL + trackW, ly + 14); ctx.stroke();
          const hx = Math.min(padL + trackW, Math.max(padL + 26, padL + (curHorseM / DATA.dist) * trackW));
          drawHorseAndJockey(hx, ly, h, prog * 95 + idx * 0.9);
        }});

        }}
        drawFrame();
        function openFullAnim() {{
          const frame = window.frameElement;
          if (!frame) return;
          const origCss = frame.style.cssText;
          const origW = cv.width;
          frame.style.cssText = "position:fixed;inset:0;width:100vw;height:100vh;z-index:999999;background:#fff;padding:8px 12px;box-sizing:border-box;overflow:hidden;display:flex;flex-direction:column;justify-content:center;";
          const availH = Math.max(240, window.innerHeight - 95);
          const availW = Math.max(800, window.innerWidth - 36);
          cv.width = Math.round(cv.height * (availW / availH));
          cv.style.width = "100%";
          cv.style.height = availH + "px";
          cv.style.maxWidth = "";
          cv.style.maxHeight = "";
          drawFrame();
          const btnF = document.getElementById("btnFull");
          btnF.innerText = "✕ 닫기";
          btnF.style.background = "#333333";
          btnF.onclick = () => {{
            frame.style.cssText = origCss;
            cv.width = origW;
            cv.style.width = "100%";
            cv.style.height = "auto";
            drawFrame();
            btnF.innerText = "⛶ 전체화면";
            btnF.style.background = "#1976d2";
            btnF.onclick = openFullAnim;
          }};
        }}
        drawFrame();
      </script>
    </div>'''

