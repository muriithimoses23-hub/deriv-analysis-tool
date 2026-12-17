import random, json, time
from collections import Counter
import pandas as pd, plotly.express as px
import streamlit as st
from websockets.sync.client import connect as ws_connect

st.set_page_config(page_title="DerivProAnalyzer - Volatility Scanner", page_icon="🔵", layout="wide")

st.markdown("""
<style>
.stApp{background:#F4F6FA;color:#111827}
.card{background:#fff;border:1px solid #D1D5DB;border-radius:16px;padding:20px;margin-bottom:16px}
.res{border:2px solid #2563EB;border-radius:16px;padding:20px;background:#fff;margin-bottom:16px}
.badge{display:inline-block;background:#DBEAFE;color:#1D4ED8;font-weight:700;padding:4px 10px;border-radius:999px;font-size:12px}
.rank{display:inline-block;background:#1E293B;color:#fff;font-weight:700;padding:5px 12px;border-radius:999px;font-size:12px}
.mtitle{font-size:26px;font-weight:800;margin:10px 0 4px}
.box{background:#F8FAFC;border:1px solid #CBD5E1;border-radius:12px;padding:12px;text-align:center}
.lbl{font-size:11px;font-weight:700;color:#64748B}
.val{font-size:24px;font-weight:800;color:#0F172A}
div.stButton > button[kind="primary"] {
    background-color: #2563EB !important;
    border-color: #2563EB !important;
    color: white !important;
    font-weight: 700 !important;
}
</style>
""", unsafe_allow_html=True)

WS = "wss://api.derivws.com/trading/v1/options/ws/public"
MARKETS = [
    ("Volatility 10 Index", "R_10"),
    ("Volatility 10 (1s) Index", "1HZ10V"),
    ("Volatility 25 Index", "R_25"),
    ("Volatility 25 (1s) Index", "1HZ25V"),
    ("Volatility 50 Index", "R_50"),
    ("Volatility 50 (1s) Index", "1HZ50V"),
    ("Volatility 75 Index", "R_75"),
    ("Volatility 75 (1s) Index", "1HZ75V"),
    ("Volatility 100 Index", "R_100"),
    ("Volatility 100 (1s) Index", "1HZ100V"),
]
S2N = {s: n for n, s in MARKETS}
N2S = {n: s for n, s in MARKETS}

RSI_LOW = 35
RSI_HIGH = 65
OU_MIN = 72.0
EO_MIN = 56.0

def fetch(sym, count=200):
    try:
        with ws_connect(WS, open_timeout=12) as ws:
            ws.send(json.dumps({
                "ticks_history": sym, "count": count,
                "end": "latest", "style": "ticks", "adjust_start_time": 1
            }))
            d = json.loads(ws.recv())
            if "error" in d:
                return None
            return [float(x) for x in d["history"]["prices"]]
    except Exception:
        return None

def digit(p):
    return int(f"{float(p):.2f}"[-1])

def rsi(prices, n=14):
    if len(prices) < n + 1:
        return 50.0
    g = l = 0.0
    for i in range(1, n + 1):
        ch = prices[-i] - prices[-i - 1]
        if ch > 0:
            g += ch
        else:
            l -= ch
    if l == 0:
        return 100.0
    rs = (g / n) / (l / n)
    return 100.0 - 100.0 / (1.0 + rs)

def scan_one(name, sym, count, mode):
    p = fetch(sym, count)
    if not p:
        return None

    ds = [digit(x) for x in p]
    c = Counter(ds)
    total = len(ds)
    counts = [c.get(d, 0) for d in range(10)]
    pcts = [x / total * 100 for x in counts]

    dev = round(sum(abs(x - 10.0) for x in pcts), 2)
    under7 = sum(counts[:7]) / total * 100
    over2 = sum(counts[3:]) / total * 100
    even = sum(counts[0::2]) / total * 100
    odd = 100.0 - even
    dev_eo = round(abs(even - 50.0), 1)

    hottest = max(range(10), key=lambda d: counts[d])
    coldest = min(range(10), key=lambda d: counts[d])
    hot_pct = pcts[hottest]
    cold_pct = pcts[coldest]

    r_val = rsi(p, 14)
    sma = sum(p[-15:]) / 15 if len(p) >= 15 else p[-1]
    prev_sma = sum(p[-16:-1]) / 15 if len(p) >= 16 else sma
    cp = p[-1]

    extreme = r_val < RSI_LOW or r_val > RSI_HIGH

    if extreme:
        trend_bias = "WAIT (RSI Extreme)"
        ou_bias = "WAIT (RSI Extreme)"
        eo_bias = "WAIT (RSI Extreme)"
        md_bias = "WAIT (RSI Extreme)"
    else:
        if cp > sma and sma > prev_sma:
            trend_bias = "CALL Bias"
        elif cp < sma and sma < prev_sma and r_val <= 45:
            trend_bias = "PUT Bias"
        else:
            trend_bias = "WAIT"

        if under7 >= OU_MIN and under7 >= over2:
            ou_bias = "DIGITUNDER 7"
        elif over2 >= OU_MIN and over2 > under7:
            ou_bias = "DIGITOVER 2"
        else:
            ou_bias = "WAIT"

        if even >= EO_MIN and even >= odd:
            eo_bias = "DIGITEVEN"
        elif odd >= EO_MIN and odd > even:
            eo_bias = "DIGITODD"
        else:
            eo_bias = "WAIT"

        if hot_pct >= 15.0:
            md_bias = f"DIGITDIFF ({hottest})"
        elif cold_pct <= 7.0:
            md_bias = f"DIGITMATCH ({coldest})"
        else:
            md_bias = "WAIT"

    if mode == "Rise / Fall":
        bias = trend_bias
        score = dev
    elif mode == "Over / Under":
        bias = ou_bias
        score = dev
    elif mode == "Even / Odd":
        bias = eo_bias
        score = dev_eo
    elif mode == "Match / Diff":
        bias = md_bias
        score = dev
    else:
        bias = "WAIT"
        for cand in (ou_bias, eo_bias, trend_bias, md_bias):
            if not cand.startswith("WAIT"):
                bias = cand
                break
        score = dev

    return {
        "name": name, "sym": sym, "sample": total,
        "dev": dev, "dev_eo": dev_eo,
        "u7": round(under7, 1), "o2": round(over2, 1),
        "ev": round(even, 1), "od": round(odd, 1),
        "rsi": round(r_val, 1),
        "hot": hottest, "hot_pct": round(hot_pct, 1),
        "cold": coldest, "cold_pct": round(cold_pct, 1),
        "trend_bias": trend_bias, "ou_bias": ou_bias,
        "eo_bias": eo_bias, "md_bias": md_bias,
        "bias": bias, "score": score,
        "prices": p, "digits": ds,
        "sma": sma, "prev_sma": prev_sma, "rsi_val": r_val, "cp": cp
    }

if "active_sym" not in st.session_state:
    st.session_state["active_sym"] = "1HZ25V"
if "scans" not in st.session_state:
    st.session_state["scans"] = []
if "chosen" not in st.session_state:
    st.session_state["chosen"] = None
if "sample" not in st.session_state:
    st.session_state["sample"] = 200

st.markdown('<div class="card">', unsafe_allow_html=True)
st.markdown("### 🔷 VOLATILITY SCANNER")
st.write("Scan every volatility market, rank them by digit deviation, then auto-select one at random across the app.")

mode = st.selectbox(
    "SCAN MODE",
    ["All Strategies", "Rise / Fall", "Over / Under", "Even / Odd", "Match / Diff"],
    index=0
)

names = [n for n, _ in MARKETS]
cur_name = S2N.get(st.session_state["active_sym"], names[3])
sel_name = st.selectbox("SELECT VOLATILITY MARKET", names, index=names.index(cur_name))
st.session_state["active_sym"] = N2S[sel_name]
st.session_state["sample"] = st.selectbox("SAMPLE SIZE", [100, 200, 500], index=1)
go_btn = st.button("🔁 SCAN VOLATILITY", use_container_width=True, type="primary")

if go_btn:
    bar = st.progress(0)
    msg = st.empty()
    rows = []
    for i, (n, s) in enumerate(MARKETS):
        msg.write(f"Scanning {n} ({s})...")
        r = scan_one(n, s, st.session_state["sample"], mode)
        if r:
            rows.append(r)
        bar.progress((i + 1) / len(MARKETS))
        time.sleep(0.04)
    bar.empty()
    msg.empty()
    if rows:
        rows.sort(key=lambda x: x["score"], reverse=True)
        for i, r in enumerate(rows, 1):
            r["rank"] = i

        valid = [r for r in rows if not r["bias"].startswith("WAIT")]
        pool = valid if valid else rows
        w = [max(r["score"], 0.5) for r in pool]
        pick = random.choices(pool, weights=w, k=1)[0]

        st.session_state["scans"] = rows
        st.session_state["chosen"] = pick
        st.session_state["active_sym"] = pick["sym"]
        st.rerun()
st.markdown("</div>", unsafe_allow_html=True)

pick = st.session_state.get("chosen")
if pick:
    st.markdown('<div class="res">', unsafe_allow_html=True)
    a, b = st.columns([3, 1])
    a.markdown('<span class="badge">AUTO-SELECTED MARKET</span>', unsafe_allow_html=True)
    b.markdown(f'<div style="text-align:right"><span class="rank">RANK #{pick["rank"]} OF 10</span></div>', unsafe_allow_html=True)
    st.markdown(f'<div class="mtitle">{pick["name"].upper()}</div>', unsafe_allow_html=True)
    st.write("Chosen at random, weighted towards markets with stronger digit deviation. Now active in every market dropdown.")
    x, y = st.columns(2)
    x.markdown(f'<div class="box"><div class="lbl">DEVIATION SCORE</div><div class="val">{pick["dev"]:.2f}</div></div>', unsafe_allow_html=True)
    y.markdown(f'<div class="box"><div class="lbl">SAMPLE SIZE</div><div class="val">{pick["sample"]}</div></div>', unsafe_allow_html=True)
    if st.button("← EXIT MATCH", use_container_width=True):
        st.session_state["chosen"] = None
        st.session_state["scans"] = []
        st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

scans = st.session_state.get("scans", [])
if scans:
    st.subheader("🏆 Market Ranking by Digit Deviation")
    st.dataframe(pd.DataFrame([{
        "Rank": r["rank"], "Market": r["name"], "Symbol": r["sym"],
        "Dev": r["dev"], "EO Dev": r["dev_eo"],
        "Under7%": r["u7"], "Over2%": r["o2"],
        "Even%": r["ev"], "Odd%": r["od"],
        "RSI": r["rsi"],
        "Trend Bias": r["trend_bias"],
        "Over/Under Bias": r["ou_bias"],
        "Even/Odd Bias": r["eo_bias"],
        "Match/Diff Bias": r["md_bias"],
        "Primary Bias": r["bias"]
    } for r in scans]), use_container_width=True)

sym = st.session_state["active_sym"]
name = S2N.get(sym, sym)
prices = fetch(sym, st.session_state["sample"])
if not prices:
    st.error("Failed to load market data.")
    st.stop()

digits = [digit(p) for p in prices]
df = pd.DataFrame({"Price": prices, "Time": pd.to_datetime(range(len(prices)), unit="s")})
df["SMA15"] = df["Price"].rolling(15).mean()

cp = prices[-1]
cd = digits[-1]
sma = float(df["SMA15"].iloc[-1])
prev_sma = float(df["SMA15"].iloc[-2]) if len(df) > 1 else sma
r = rsi(prices, 14)
trend = "UPTREND 📈" if cp > sma else "DOWNTREND 📉"

st.markdown("---")
st.subheader(f"📡 Active Market: {name} ({sym})")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Current Price", f"{cp:.2f}")
m2.metric("Last Digit", cd)
m3.metric("RSI (14)", f"{r:.1f}")
m4.metric("Trend", trend)

tab1, tab2 = st.tabs(["📈 Digits & Charts", "🎯 All Strategy Signals"])

with tab1:
    recent = digits[-100:]
    c = Counter(recent)
    ddf = pd.DataFrame({
        "Digit": list(range(10)),
        "Percent": [round(c.get(d, 0) / max(1, len(recent)) * 100, 1) for d in range(10)]
    })
    fig = px.bar(ddf, x="Digit", y="Percent", text="Percent", title="Last 100 Ticks Digit %")
    fig.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
    st.plotly_chart(fig, use_container_width=True)
    st.line_chart(df.set_index("Time")[["Price", "SMA15"]])

with tab2:
    last5 = digits[-5:]
    recent = digits[-100:]
    ev_pct = sum(1 for d in recent if d % 2 == 0) / max(1, len(recent)) * 100
    od_pct = 100.0 - ev_pct
    c = Counter(recent)
    counts = [c.get(d, 0) for d in range(10)]
    total = max(1, len(recent))
    pcts = [x / total * 100 for x in counts]
    hottest = max(range(10), key=lambda d: counts[d])
    coldest = min(range(10), key=lambda d: counts[d])
    hot_pct = pcts[hottest]
    cold_pct = pcts[coldest]

    # Always define these so Detail strings never throw NameError
    under7_val = sum(counts[:7]) / total * 100
    over2_val = sum(counts[3:]) / total * 100

    extreme = r < RSI_LOW or r > RSI_HIGH

    if extreme:
        trend_sig = "WAIT (RSI Extreme)"
        ou_sig = "WAIT (RSI Extreme)"
        eo_sig = "WAIT (RSI Extreme)"
        md_sig = "WAIT (RSI Extreme)"
    else:
        if cp > sma and sma > prev_sma:
            trend_sig = "CALL Bias"
        elif cp < sma and sma < prev_sma and r <= 45:
            trend_sig = "PUT Bias"
        else:
            trend_sig = "WAIT"

        if under7_val >= OU_MIN and under7_val >= over2_val:
            ou_sig = "DIGITUNDER 7"
        elif over2_val >= OU_MIN and over2_val > under7_val:
            ou_sig = "DIGITOVER 2"
        else:
            ou_sig = "WAIT"

        if ev_pct >= EO_MIN and ev_pct >= od_pct:
            eo_sig = "DIGITEVEN"
        elif od_pct >= EO_MIN and od_pct > ev_pct:
            eo_sig = "DIGITODD"
        else:
            eo_sig = "WAIT"

        if hot_pct >= 15.0:
            md_sig = f"DIGITDIFF ({hottest})"
        elif cold_pct <= 7.0:
            md_sig = f"DIGITMATCH ({coldest})"
        else:
            md_sig = "WAIT"

    sig_rows = [
        {
            "Strategy": "Rise / Fall (Up / Down)",
            "Suggested Signal": trend_sig,
            "How to set in Dashboard": "Contract = CALL or PUT. Auto-Follow Trend optional.",
            "Detail": f"Price {cp:.2f}, SMA15 {sma:.2f} ({'rising' if sma >= prev_sma else 'falling'}), RSI {r:.1f}"
        },
        {
            "Strategy": "Over / Under",
            "Suggested Signal": ou_sig,
            "How to set in Dashboard": "Contract = DIGITOVER (Barrier 2) or DIGITUNDER (Barrier 7).",
            "Detail": f"Under 7: {under7_val:.1f}% | Over 2: {over2_val:.1f}% | RSI {r:.1f}"
        },
        {
            "Strategy": "Even / Odd",
            "Suggested Signal": eo_sig,
            "How to set in Dashboard": "Contract = DIGITEVEN or DIGITODD. No barrier needed.",
            "Detail": f"Even: {ev_pct:.1f}% | Odd: {od_pct:.1f}% | RSI {r:.1f}"
        },
        {
            "Strategy": "Match / Diff",
            "Suggested Signal": md_sig,
            "How to set in Dashboard": "Contract = DIGITDIFF or DIGITMATCH. Barrier = digit shown in brackets.",
            "Detail": f"Hottest: {hottest} ({hot_pct:.1f}%) | Coldest: {coldest} ({cold_pct:.1f}%) | RSI {r:.1f}"
        }
    ]

    st.markdown(f"**Selected Scan Mode:** `{mode}`")
    if pick and pick["sym"] == sym:
        st.info(f"**Selected Mode Bias for {name}:** {pick['bias']}")
    st.dataframe(pd.DataFrame(sig_rows), use_container_width=True)

    if len(last5) == 5 and all(d >= 5 for d in last5):
        st.success(f"Streak Signal: 5 High digits {last5} — watch DIGITUNDER 7")
    elif len(last5) == 5 and all(d <= 4 for d in last5):
        st.success(f"Streak Signal: 5 Low digits {last5} — watch DIGITOVER 2")
    else:
        st.caption(f"Current last 5 digits: {last5}")

st.caption("Demo and educational analysis only. Synthetic indices use an RNG; digit deviation does not guarantee future results.")