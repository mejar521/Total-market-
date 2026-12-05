import sqlite3
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="Free All Market Terminal", page_icon="📊", layout="wide")
DB=Path(__file__).with_name("paper_account.db")
START_CASH=100000.0
MARKETS={
"Forex":{"EUR/USD":"EURUSD=X","GBP/USD":"GBPUSD=X","USD/JPY":"JPY=X","AUD/USD":"AUDUSD=X","USD/CAD":"CAD=X","USD/CHF":"CHF=X"},
"Indian Stocks":{"NIFTY 50":"^NSEI","BANK NIFTY":"^NSEBANK","RELIANCE":"RELIANCE.NS","TCS":"TCS.NS","INFOSYS":"INFY.NS","HDFC BANK":"HDFCBANK.NS"},
"US Stocks":{"S&P 500":"^GSPC","NASDAQ":"^IXIC","Apple":"AAPL","Microsoft":"MSFT","NVIDIA":"NVDA","Tesla":"TSLA"},
"Crypto":{"Bitcoin":"BTC-USD","Ethereum":"ETH-USD","Solana":"SOL-USD"},
"Commodities":{"Gold Futures":"GC=F","Silver Futures":"SI=F","WTI Crude":"CL=F"}}

@st.cache_data(ttl=90)
def history(symbol,period,interval):
    try:
        d=yf.Ticker(symbol).history(period=period,interval=interval)
        if d is None or d.empty: return pd.DataFrame()
        d=d.reset_index()
        tc="Datetime" if "Datetime" in d.columns else "Date"
        if tc not in d.columns: tc=d.columns[0]
        return d.rename(columns={tc:"Time"})
    except Exception: return pd.DataFrame()

def indicators(d):
    x=d.copy()
    c=x["Close"].astype(float)
    x["SMA20"]=c.rolling(20).mean()
    x["SMA50"]=c.rolling(50).mean()
    delta=c.diff()
    gain=delta.clip(lower=0).rolling(14).mean()
    loss=(-delta.clip(upper=0)).rolling(14).mean()
    rs=gain/loss.replace(0,np.nan)
    x["RSI14"]=100-(100/(1+rs))
    e12=c.ewm(span=12,adjust=False).mean()
    e26=c.ewm(span=26,adjust=False).mean()
    x["MACD"]=e12-e26
    return x

def init_db():
    with sqlite3.connect(DB) as c:
        c.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY,value REAL)")
        c.execute("CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT,time_utc TEXT,symbol TEXT,side TEXT,qty REAL,price REAL,notional REAL)")
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('cash',?)",(START_CASH,))
def cash():
    init_db()
    with sqlite3.connect(DB) as c: return float(c.execute("SELECT value FROM settings WHERE key='cash'").fetchone()[0])
def orders():
    init_db()
    with sqlite3.connect(DB) as c: rows=c.execute("SELECT id,time_utc,symbol,side,qty,price,notional FROM orders ORDER BY id DESC").fetchall()
    return pd.DataFrame(rows,columns=["ID","Time UTC","Symbol","Side","Quantity","Price","Notional"])
def reset():
    with sqlite3.connect(DB) as c:
        c.execute("DELETE FROM orders")
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('cash',?)",(START_CASH,))
def place(sym,side,qty,price):
    if not sym or qty<=0 or price<=0: raise ValueError("Enter a valid symbol, quantity and price.")
    amount=qty*price
    with sqlite3.connect(DB) as c:
        bal=float(c.execute("SELECT value FROM settings WHERE key='cash'").fetchone()[0])
        if side=="BUY":
            if amount>bal: raise ValueError("Insufficient virtual cash.")
            bal-=amount
        else:
            owned=c.execute("SELECT COALESCE(SUM(CASE WHEN side='BUY' THEN qty ELSE -qty END),0) FROM orders WHERE symbol=?",(sym,)).fetchone()[0]
            if qty>float(owned): raise ValueError("Cannot sell more units than the paper account owns.")
            bal+=amount
        c.execute("UPDATE settings SET value=? WHERE key='cash'",(bal,))
        c.execute("INSERT INTO orders(time_utc,symbol,side,qty,price,notional) VALUES(?,?,?,?,?,?)",
                  (datetime.now(timezone.utc).isoformat(),sym,side,qty,price,amount))

st.title("📊 Free All Market Terminal")
st.caption("Multi-market learning • Technical analysis • Virtual paper trading")
st.warning("Educational use only. Data may be delayed or unavailable. No real orders are placed.")
with st.sidebar:
    st.header("Market controls")
    group=st.selectbox("Market",list(MARKETS))
    name=st.selectbox("Instrument",list(MARKETS[group]))
    symbol=MARKETS[group][name]
    period=st.selectbox("History",["1mo","3mo","6mo","1y","2y"],index=1)
    interval=st.selectbox("Interval",["1d","1h","30m","15m"])
    if st.button("Reset virtual account"):
        reset(); st.success("Virtual account reset.")
d=history(symbol,period,interval)
if d.empty:
    st.error("No data returned. Try another symbol, period or interval.")
    st.stop()
d=indicators(d)
last=d.iloc[-1]; prev=d.iloc[-2] if len(d)>1 else last
price=float(last["Close"]); change=price-float(prev["Close"])
pct=change/float(prev["Close"])*100 if float(prev["Close"]) else 0
if len(d)>=50 and pd.notna(last["SMA20"]) and pd.notna(last["SMA50"]):
    trend="Bullish bias" if price>last["SMA20"]>last["SMA50"] else ("Bearish bias" if price<last["SMA20"]<last["SMA50"] else "Mixed / sideways")
else: trend="Insufficient history"
a,b,c,e=st.columns(4)
a.metric("Latest available price",f"{price:,.4f}",f"{change:+,.4f}")
b.metric("Change",f"{pct:+.2f}%")
c.metric("Trend estimate",trend)
e.metric("Virtual cash",f"${cash():,.2f}")
st.caption(f"{name} ({symbol}) • Last returned bar: {last['Time']} • Yahoo Finance via yfinance")
t1,t2,t3,t4=st.tabs(["Chart & Indicators","Watchlist","Paper Trading","Data limitations"])
with t1:
    fig=go.Figure()
    fig.add_trace(go.Candlestick(x=d["Time"],open=d["Open"],high=d["High"],low=d["Low"],close=d["Close"],name="Price"))
    fig.add_trace(go.Scatter(x=d["Time"],y=d["SMA20"],name="SMA20"))
    fig.add_trace(go.Scatter(x=d["Time"],y=d["SMA50"],name="SMA50"))
    fig.update_layout(template="plotly_dark",height=550,xaxis_rangeslider_visible=False)
    st.plotly_chart(fig,use_container_width=True)
    x,y,z=st.columns(3)
    x.metric("RSI (14)","N/A" if pd.isna(last["RSI14"]) else f"{last['RSI14']:.1f}")
    y.metric("MACD","N/A" if pd.isna(last["MACD"]) else f"{last['MACD']:.5f}")
    recent=d.tail(20)
    z.metric("20-bar range",f"{recent['Low'].min():.4f} – {recent['High'].max():.4f}")
    st.caption("Indicators are historical calculations, not predictions.")
with t2:
    rows=[]
    for g,items in MARKETS.items():
        for label,tick in items.items():
            q=history(tick,"5d","1d")
            if not q.empty:
                q=q.dropna(subset=["Close"])
                if len(q):
                    p=float(q["Close"].iloc[-1]); p0=float(q["Close"].iloc[-2]) if len(q)>1 else p
                    rows.append({"Market":g,"Name":label,"Symbol":tick,"Latest available":p,"Change %":(p-p0)/p0*100 if p0 else 0})
    if rows: st.dataframe(pd.DataFrame(rows),use_container_width=True,hide_index=True)
    else: st.info("No watchlist data returned. Try later.")
with t3:
    st.write(f"Virtual cash: **${cash():,.2f}**")
    st.caption("Simplified simulation; excludes fees, taxes, spreads, slippage and market impact.")
    with st.form("paper_order"):
        sym=st.text_input("Ticker symbol",value=symbol)
        side=st.radio("Side",["BUY","SELL"],horizontal=True)
        qty=st.number_input("Quantity",min_value=0.0001,value=1.0,step=1.0)
        fill=st.number_input("Simulated price",min_value=0.000001,value=max(price,0.000001),format="%.6f")
        submit=st.form_submit_button("Record virtual order")
        if submit:
            try: place(sym.strip().upper(),side,float(qty),float(fill)); st.success("Virtual order recorded."); st.rerun()
            except Exception as err: st.error(str(err))
    h=orders()
    if h.empty: st.info("No virtual orders yet.")
    else:
        st.dataframe(h,use_container_width=True,hide_index=True)
        st.download_button("Download order history CSV",h.to_csv(index=False),"paper_orders.csv","text/csv")
with t4:
    st.markdown("""
- Yahoo Finance through `yfinance` is an unofficial access route; data can be delayed, incomplete, rate-limited or unavailable.
- This is not an exchange-certified real-time feed.
- COT reports are periodic futures positioning data, not live spot-FX orders.
- No public dashboard can show every bank's private live positions or orders.
- Trend, RSI and MACD are descriptive calculations, not guaranteed predictions.
- Paper fills are hypothetical and do not model real execution costs.
""")
