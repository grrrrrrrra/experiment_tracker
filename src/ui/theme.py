"""Original inline vector illustrations. No remote assets or JavaScript."""

import streamlit as st


def cat(coat: str, patch: str) -> str:
    return f"""<svg viewBox="0 0 112 74" width="86" height="58" fill="{coat}"
 stroke="#251c32" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round">
 <g class="bounce">
 <path class="tail" d="M32 42 Q13 45 11 24 Q10 14 17 18 Q21 20 20 27 Q20 36 35 33"/>
 <path class="leg" d="M33 45v17q5 6 11 0l3-17"/>
 <path class="leg alt" d="M62 45v17q5 6 11 0l3-17"/>
 <rect x="26" y="29" width="58" height="29" rx="14"/>
 <path stroke="{patch}" stroke-width="6" d="M40 32l2 7m10-7 1 6"/>
 <path class="leg alt" d="M38 49v13q5 7 11 0l2-12" />
 <path class="leg" d="M67 49v13q5 7 11 0l2-12"/>
 <path d="M61 28L63 7l13 11q6-2 12 0L100 7l1 23q6 22-21 22T61 28Z"/>
 <path fill="#ff9faf" stroke="none" d="M66 22l1-8 6 6m19 0 6-6v9"/>
 <path stroke="{patch}" stroke-width="4" d="M79 20v5m6-5v4"/>
 <path d="M73 32v3m18-3v3m-12 5q2 3 4 0 2 3 4 0" fill="none"/>
 <path stroke="#fa8698" stroke-width="3" d="M68 39h4m21 0h4"/>
 <path d="M80 37h5l-2 2z"/>
 </g></svg>"""


def theme() -> list[str]:
    st.sidebar.markdown('<div class="brand">PurrTrace</div>', unsafe_allow_html=True)
    cats = (
        st.sidebar.radio("Оформление", ["Cats Mode", "Классическая тёмная"], horizontal=True)
        == "Cats Mode"
    )
    accent = "#ffbf86" if cats else "#86dfcc"
    panel = "#302338" if cats else "#1a2130"
    bg = "#21192c" if cats else "#10141d"
    st.markdown(
        """<style>
 [data-testid="stAppDeployButton"],.stAppDeployButton{display:none!important}
 .block-container{padding-top:3.6rem;max-width:1440px}
 .brand{font-size:23px;font-weight:750;letter-spacing:-.8px;margin-bottom:12px;color:ACCENT}
 [data-testid="stAppViewContainer"],[data-testid="stApp"]{background:BG}
 [data-testid="stHeader"]{background:transparent}
 [data-testid="stSidebar"]{background:PANEL}
 [data-testid="stMetric"]{background:PANEL;padding:14px 18px;border-radius:14px;
 border:1px solid #ffffff15;border-top:3px solid ACCENT}
 [data-testid="stMetricValue"]{font-weight:650;font-variant-numeric:tabular-nums}
 </style>""".replace("ACCENT", accent)
        .replace("PANEL", panel)
        .replace("BG", bg),
        unsafe_allow_html=True,
    )
    if cats:
        moving = st.sidebar.toggle("Анимация котов", True)
        animals = "".join(
            '<div class="runner">' + cat(a, b) + "</div>"
            for a, b in [("#ffae59", "#c76334"), ("#fff1df", "#9d82ba"), ("#abb9db", "#63759b")]
        )
        scene = """<!doctype html><html><head><style>body{margin:0;overflow:hidden}
 .track{height:86px;overflow:hidden;position:relative;border-radius:18px;
 background:radial-gradient(circle at 85% 26%,#ffe5ac 0 12px,transparent 13px),
 linear-gradient(175deg,#392950,#725077 85%,#443350 86%);border-bottom:3px solid #efb886}
 .stars{color:#ffe0aa;letter-spacing:3vw;padding-left:5%;white-space:nowrap}
 .runner{position:absolute;bottom:0;left:0;animation:cross 19s linear infinite}
 .runner:nth-child(3){animation-duration:24s;animation-delay:-12s}
 .runner:nth-child(4){animation-duration:16s;animation-delay:-5s}
 .runner svg{display:block;overflow:visible}
 .bounce{animation:hop .44s ease-in-out infinite alternate}
 .leg,.tail{transform-box:fill-box;transform-origin:top center;
 animation:stride .22s ease-in-out infinite alternate}
 .tail{transform-origin:right bottom;animation-duration:.55s}
 .alt{animation-direction:alternate-reverse}
 @keyframes cross{from{left:-100px}to{left:100%}}
 @keyframes hop{to{transform:translateY(-5px)}}
 @keyframes stride{from{transform:rotate(-27deg)}to{transform:rotate(27deg)}}
 .still .runner{animation:none;position:relative;display:inline-block;margin-left:12%}
 .still *{animation-play-state:paused!important}
 @media(prefers-reduced-motion:reduce){.track *{animation-play-state:paused!important}}
 .runner:nth-child(2){animation-delay:-16s}</style></head><body>"""
        st.iframe(
            scene
            + '<div aria-hidden="true" class="track '
            + ("" if moving else "still")
            + '"><div class="stars">✦ · ✧ · ✦ · ✧ · ✦ · ✧ · ✦</div>'
            + animals
            + "</div></body></html>",
            height=92,
        )
    return [accent, "#b6a0ff", "#65cafa", "#ff809c", "#a6df82", "#f5df73"]
