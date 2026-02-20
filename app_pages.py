import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import random
import time
from datetime import datetime
from database import get_connection
from market_data import get_live_exchange_price, get_intraday_data, fetch_nse_news, fetch_stock_data, add_stock_to_db
from utils import save_trade_to_file

def show_dashboard(conn, user_email):
    st.header(f"📊 Market Overview - {datetime.now().strftime('%d %b %Y')}")
    c = conn.cursor()
    c.execute("SELECT balance FROM users WHERE email=%s", (user_email,))
    balance = c.fetchone()[0]

    col1, col2 = st.columns(2)
    col1.metric("Wallet Balance", f"₹ {balance:,.2f}")

    df_stocks = pd.read_sql("SELECT symbol, company_name, prev_close, today_open FROM stocks", conn)

    if not df_stocks.empty:
        df_stocks['Change %'] = ((df_stocks['today_open'] - df_stocks['prev_close']) / df_stocks['prev_close'] * 100).round(2)
        st.dataframe(df_stocks, use_container_width=True, hide_index=True)
    else:
        st.info("No stocks available in the market.")

def show_live_market(conn, user_email):
    st.header("📈 Live Trading Terminal")
    COMMISSION_FLAT = 20.0
    COMMISSION_PCT = 0.0005
    ADMIN_EMAIL = "admin@quantify.com"
    c = conn.cursor()

    stocks = pd.read_sql("SELECT symbol, today_open FROM stocks", conn)
    if stocks.empty:
        st.warning("No stocks found. Go to 'Manage Stocks' to add some.")
        return

    col_list, col_chart = st.columns([1, 2])

    with col_list:
        stock = st.selectbox("Select Stock", stocks["symbol"])
        base = stocks[stocks["symbol"] == stock]["today_open"].iloc[0]
        price, time_stamp = get_live_exchange_price(stock)

        if price is None:
            st.warning("📴 Live market data unavailable")
            return
            
        st.metric("Live Price", f"₹ {price:,.2f}", delta=round(price - base, 2))
        st.divider()

        qty = st.number_input("Quantity", min_value=1, value=1)
        action = st.radio("Action", ["BUY", "SELL"], horizontal=True)
        order_type = st.selectbox("Order Type", ["MARKET", "LIMIT BUY", "LIMIT SELL", "STOP-LOSS"])

        trigger_price = None
        if order_type != "MARKET":
            trigger_price = st.number_input("Trigger Price (₹)", min_value=0.1, value=float(price))

        total = price * qty
        st.write(f"**Total Value:** ₹ {total:,.2f}")

        if st.button("Confirm Order", use_container_width=True):
            total_trade_value = price * qty
            brokerage = max(COMMISSION_FLAT, total_trade_value * COMMISSION_PCT)
            c.execute("SELECT balance FROM users WHERE email=%s", (user_email,))
            user_balance = c.fetchone()[0]

            if order_type in ["LIMIT BUY", "LIMIT SELL", "STOP-LOSS"]:
                c.execute("""
                    INSERT INTO transactions (email, symbol, qty, price, action, order_type, trigger_price, status) 
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'PENDING')
                """, (user_email, stock, qty, price, action, order_type, trigger_price))
                conn.commit()
                st.info(f"Limit Order placed at ₹{trigger_price}. It will execute when the price hits this target.")
                st.rerun()

            if order_type == "MARKET":
                if action == "BUY":
                    grand_total = total_trade_value + brokerage
                    if user_balance >= grand_total:
                        c.execute("UPDATE users SET balance = balance - %s WHERE email = %s", (grand_total, user_email))
                        c.execute("UPDATE users SET balance = balance + %s WHERE email = %s", (brokerage, ADMIN_EMAIL))
                        c.execute("""
                            INSERT INTO transactions (email, symbol, qty, price, action, order_type,status) 
                            VALUES (%s, %s, %s, %s, 'BUY', 'MARKET','COMPLETE')
                        """, (user_email, stock, qty, price))
                        conn.commit()
                        save_trade_to_file(user_email, stock, qty, price, "BUY", "MARKET", brokerage)
                        st.rerun()
                    else:
                        st.error(f"Insufficient funds. You need ₹{grand_total - user_balance:.2f} more.")

                elif action == "SELL":
                    user_receives = total_trade_value - brokerage
                    c.execute("SELECT COALESCE(SUM(CASE WHEN action='BUY' THEN qty ELSE -qty END),0) FROM transactions WHERE email=%s AND symbol=%s", (user_email, stock))
                    holding = c.fetchone()[0]
                    if holding >= qty:
                        c.execute("UPDATE users SET balance = balance + %s WHERE email = %s", (user_receives, user_email))
                        c.execute("UPDATE users SET balance = balance + %s WHERE email = %s", (brokerage, ADMIN_EMAIL))
                        c.execute("""
                            INSERT INTO transactions (email, symbol, qty, price, action, order_type, status) 
                            VALUES (%s, %s, %s, %s, 'SELL', 'MARKET', 'COMPLETE')
                        """, (user_email, stock, qty, price))
                        conn.commit()
                        save_trade_to_file(user_email, stock, qty, price, "SELL", "MARKET", brokerage)
                        st.success(f"Sold successfully! ₹{brokerage:.2f} brokerage sent to Admin.")
                        st.rerun()
                    else:
                        st.error("Not enough shares to sell.")

    with col_chart:
        col_header, col_btn = st.columns([4,1])
        col_header.subheader(f"{stock} Intraday Chart")
        if col_btn.button("🔄"):
            st.rerun()
        data = get_intraday_data(stock)
        if data is None or data.empty:
            st.warning("⚠️ Waiting for market data...")
        else:
            chart_date = data['Datetime'].iloc[0].strftime('%d %b %Y')
            fig = go.Figure()
            fig.add_trace(go.Candlestick(x=data['Datetime'], open=data['Open'], high=data['High'], low=data['Low'], close=data['Close'], name='Price'))
            fig.update_layout(height=500, xaxis_rangeslider_visible=False, template="plotly_white", title=f"<b>{stock}</b> • {chart_date} (5m Interval)", yaxis_title="Price (INR)", margin=dict(l=20, r=20, t=50, b=20))
            st.plotly_chart(fig, use_container_width=True)

    st.subheader(f"📰 News for {stock}")
    stock_name = stock.split(".")[0].lower()
    news = fetch_nse_news(30)
    filtered = [n for n in news if stock_name in n["summary"].lower()]
    if filtered:
        for n in filtered[:5]:
            st.markdown(f"**{n['title']}**")
            st.write(n["summary"])
            st.markdown(f"[Read more]({n['link']})")
            st.divider()
    else:
        st.info("No NSE news found for this stock yet.")

def show_watchlist(conn, user_email):
    c = conn.cursor()
    stocks = pd.read_sql("SELECT symbol, today_open FROM stocks", conn)
    add_stock = st.selectbox("Add Stock", stocks["symbol"])

    if st.button("Add to Watchlist"):
        try:
            c.execute("INSERT INTO watchlist (email,symbol) VALUES (%s,%s)", (user_email, add_stock))
            conn.commit()
            st.success("Added")
        except:
            st.warning("Already in watchlist")

    wl_data = pd.read_sql("""
        SELECT w.symbol, s.today_open
        FROM watchlist w JOIN stocks s ON w.symbol=s.symbol
        WHERE w.email=%s
    """, conn, params=(user_email,))

    if not wl_data.empty:
        wl_data['Live Price'] = wl_data['symbol'].apply(lambda x: get_live_exchange_price(x)[0])
        st.dataframe(wl_data, use_container_width=True)

def show_portfolio(conn, user_email):
    st.header("💼 My Portfolio")
    c = conn.cursor()
    df = pd.read_sql("""
        SELECT symbol,
        SUM(CASE WHEN action='BUY' THEN qty ELSE -qty END) qty,
        SUM(CASE WHEN action='BUY' THEN price*qty ELSE -price*qty END) invested
        FROM transactions
        WHERE email=%s
        GROUP BY symbol
        HAVING qty>0
    """, conn, params=(user_email,))

    if not df.empty:
        with st.spinner("Fetching real-time market valuations..."):
            df["Current Price"] = df["symbol"].apply(lambda sym: get_live_exchange_price(sym)[0])
            df = df.dropna(subset=["Current Price"])
            df["Current Value"] = df["Current Price"] * df["qty"]
            df["P/L"] = df["Current Value"] - df["invested"]
            df["P/L %"] = (df["P/L"] / df["invested"] * 100).round(2)

            col_metrics1, col_metrics2, col_metrics3 = st.columns(3)
            total_invested = df["invested"].sum()
            current_value = df["Current Value"].sum()
            total_pl = current_value - total_invested
            
            col_metrics1.metric("Invested", f"₹ {total_invested:,.2f}")
            col_metrics2.metric("Current Value", f"₹ {current_value:,.2f}")
            col_metrics3.metric("Total P/L", f"₹ {total_pl:,.2f}", delta=f"{total_pl:,.2f}")

            col_charts1, col_charts2 = st.columns(2)
            with col_charts1:
                st.subheader("Asset Allocation")
                fig_pie = go.Figure(data=[go.Pie(labels=df['symbol'], values=df['Current Value'], hole=.4)])
                fig_pie.update_layout(height=350, margin=dict(t=0, b=0, l=0, r=0))
                st.plotly_chart(fig_pie, use_container_width=True)

            with col_charts2:
                st.subheader("Stock-wise P/L")
                colors = ['#2ecc71' if val >= 0 else '#e74c3c' for val in df['P/L']]
                fig_bar = go.Figure(data=[go.Bar(x=df['symbol'], y=df['P/L'], marker_color=colors)])
                fig_bar.update_layout(height=350, margin=dict(t=0, b=0, l=0, r=0))
                st.plotly_chart(fig_bar, use_container_width=True)

            st.subheader("Holdings Details")
            st.dataframe(df[["symbol", "qty", "invested", "Current Price", "Current Value", "P/L", "P/L %"]], use_container_width=True, hide_index=True)

            st.write("---")
            st.subheader("⏳ Pending Orders")
            pending_df = pd.read_sql("""
                SELECT id, symbol, qty, action, order_type, trigger_price 
                FROM transactions 
                WHERE email=%s AND status='PENDING'
            """, conn, params=(user_email,))

            if not pending_df.empty:
                h_col1, h_col2, h_col3, h_col4, h_col5, h_col6 = st.columns([2, 1, 1, 2, 2, 1])
                h_col1.write("**Stock**")
                h_col2.write("**Qty**")
                h_col3.write("**Action**")
                h_col4.write("**Type**")
                h_col5.write("**Trigger**")
                h_col6.write("**Cancel**")

                for _, row in pending_df.iterrows():
                    c1, c2, c3, c4, c5, c6 = st.columns([2, 1, 1, 2, 2, 1])
                    c1.write(row['symbol'])
                    c2.write(row['qty'])
                    c3.write(row['action'])
                    c4.write(row['order_type'])
                    c5.write(f"₹{row['trigger_price']}")
                    if c6.button("❌", key=f"cancel_{row['id']}"):
                        try:
                            c.execute("DELETE FROM transactions WHERE id=%s AND email=%s", (row['id'], user_email))
                            conn.commit()
                            st.toast(f"Order for {row['symbol']} cancelled.")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Error: {e}")
            else:
                st.info("No pending orders at the moment.")
    else:
        st.info("You don't own any stocks yet. Go to 'Live Market' to buy some!")

def show_history(conn, user_email):
    st.header("📜 Transaction History")
    df = pd.read_sql("""
        SELECT symbol, qty, price, action, order_type, timestamp
        FROM transactions
        WHERE email=%s
        ORDER BY timestamp DESC
    """, conn, params=(user_email,))
    st.dataframe(df, use_container_width=True)

def show_add_funds(conn, user_email):
    st.header("💳 Add Funds to Wallet")
    c = conn.cursor()
    col1, col2 = st.columns([1, 1])

    with col1:
        amt = st.number_input("Enter Amount (₹)", min_value=100.0, step=100.0, help="Minimum deposit is ₹100")
        method = st.selectbox("Payment Method", ["UPI", "Net Banking", "Debit Card"])

        if st.button("Proceed to Pay", use_container_width=True):
            if amt < 100:
                st.error("Minimum amount is ₹100")
            else:
                with st.status("Connecting to Payment Gateway...", expanded=True) as status:
                    st.write("Verifying Bank Details...")
                    time.sleep(1)
                    st.write("Waiting for User Confirmation...")
                    time.sleep(1.5)
                    st.write("Payment Authorized!")
                    status.update(label="Payment Successful!", state="complete", expanded=False)

                tx_id = f"TXN{random.randint(100000, 999999)}"
                try:
                    c.execute("UPDATE users SET balance = balance + %s WHERE email = %s", (amt, user_email))
                    conn.commit()
                    st.success(f"Successfully added ₹{amt:,.2f} to your account!")
                    st.info(f"Transaction ID: {tx_id}")
                    time.sleep(2)
                    st.rerun()
                except Exception as e:
                    st.error(f"Transaction Failed: {e}")

    with col2:
        c.execute("SELECT balance FROM users WHERE email=%s", (user_email,))
        current_bal = c.fetchone()[0]
        st.metric("Current Available Balance", f"₹ {current_bal:,.2f}")
        st.warning("""
        **Note:** * Funds will reflect in your account immediately.
        * Please do not refresh the page during transaction.
        """)

def show_news():
    st.header("📰 Indian NSE Market News")
    news = fetch_nse_news(20)
    for n in news:
        st.subheader(n["title"])
        st.write(n["summary"])
        st.markdown(f"[Read full article]({n['link']})")
        st.divider()

def show_admin_dashboard(conn):
    st.header("📊 Platform Overview")
    users = pd.read_sql("SELECT * FROM users", conn)
    tx = pd.read_sql("SELECT * FROM transactions", conn)
    stocks = pd.read_sql("SELECT * FROM stocks", conn)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Users", len(users))
    col2.metric("Active Users", (users["status"]=="ACTIVE").sum())
    col3.metric("Suspended Users", (users["status"]=="SUSPENDED").sum())
    col4.metric("Stocks Listed", len(stocks))

    st.divider()
    st.subheader("Top Traders")
    if not tx.empty:
        top = users.sort_values("balance", ascending=False).head(10)
        chart_df = top.set_index("username")["balance"]
        st.bar_chart(chart_df)

def show_leaderboard(conn):
    st.header("🏆 Leaderboard & User Management")
    users = pd.read_sql("SELECT * FROM users", conn)
    tx = pd.read_sql("SELECT email, symbol, qty, action FROM transactions", conn)

    search = st.text_input("Search user")
    unique_stocks = tx['symbol'].unique()
    live_prices = {s: get_live_exchange_price(s)[0] for s in unique_stocks}

    leaderboard = []
    for _, u in users.iterrows():
        portfolio_value = u["balance"]
        user_tx = tx[tx["email"] == u["email"]]
        for sym in user_tx["symbol"].unique():
            qty = user_tx[user_tx["symbol"] == sym].apply(lambda x: x["qty"] if x["action"]=="BUY" else -x["qty"], axis=1).sum()
            if qty>0:
                price = live_prices.get(sym)
                if price:
                    portfolio_value += price*qty
        leaderboard.append({"User": u["username"], "Email": u["email"], "Portfolio Value": portfolio_value, "Status": u["status"]})

    lb_df = pd.DataFrame(leaderboard).sort_values("Portfolio Value", ascending=False)
    lb_df["Rank"] = range(1, len(lb_df)+1)
    if search:
        lb_df = lb_df[lb_df["User"].str.contains(search, case=False)]

    for _, row in lb_df.iterrows():
        col1, col2, col3, col4, col5, col6, col7 = st.columns([1, 2, 2, 2, 2, 2, 2])
        col1.write(row["Rank"])
        col2.write(row["User"])
        col3.write(f"₹ {row['Portfolio Value']:.2f}")
        col4.write(row["Status"])
        if col5.button("View", key="v_"+row["Email"]):
            user_details = pd.read_sql("SELECT * FROM users WHERE email=%s", conn, params=(row["Email"],))
            st.json(user_details.iloc[0].to_dict())
        reason = col6.text_input("Reason", key="r_"+row["Email"])
        with conn.cursor() as cursor:
            if row["Status"]=="ACTIVE":
                if col7.button("Suspend", key="s_"+row["Email"]):
                    cursor.execute("UPDATE users SET status='SUSPENDED', suspend_reason=%s WHERE email=%s", (reason, row["Email"]))
                    conn.commit()
                    st.success(f"{row['User']} suspended")
                    st.rerun()
            else:
                if col7.button("Unsuspend", key="u_"+row["Email"]):
                    cursor.execute("UPDATE users SET status='ACTIVE', suspend_reason=NULL WHERE email=%s", (row["Email"],))
                    conn.commit()
                    st.success(f"{row['User']} restored")
                    st.rerun()

def show_transaction_inspector(conn):
    st.header("📜 All Transactions")
    tx = pd.read_sql("SELECT email, symbol, qty, price, action, status, timestamp FROM transactions ORDER BY timestamp DESC", conn)
    st.dataframe(tx, use_container_width=True)

def show_manage_stocks(conn):
    st.header("🛠️ Real-Time Stock Management")
    with st.expander("➕ Add New Stock", expanded=True):
        col1, col2 = st.columns([3, 1])
        new_ticker = col1.text_input("Ticker Symbol")
        if col2.button("Add/Update Stock", use_container_width=True):
            if new_ticker:
                new_ticker = new_ticker + '.NS' if not ('.NS' in new_ticker or '.BO' in new_ticker) else new_ticker
                success = add_stock_to_db(new_ticker.upper(), conn)
                if success:
                    st.success("Stock Added/Updated")
                    st.rerun()
                else:
                    st.warning("Enter Valid stock")

    st.divider()
    db_stocks = pd.read_sql("SELECT symbol, company_name FROM stocks", conn)
    if not db_stocks.empty:
        stock_list = db_stocks['symbol'].tolist()
        selected_stock = st.selectbox("Select stock", stock_list)
        full_ticker = selected_stock + '.NS' if not ('.NS' in selected_stock or '.BO' in selected_stock) else selected_stock
        btn1, btn2, _ = st.columns([1, 1, 2])
        if btn1.button("🔄 Sync & Preview Data"):
            stock_info = fetch_stock_data(full_ticker)
            if stock_info:
                with conn.cursor() as c:
                    c.execute("UPDATE stocks SET today_open=%s, prev_close=%s, company_name=%s WHERE symbol=%s", (stock_info['today_open'], stock_info['prev_close'], stock_info['company_name'], selected_stock))
                    conn.commit()
                st.success("Database Updated")
        if btn2.button("🗑️ Delete Stock"):
            with conn.cursor() as c:
                c.execute("DELETE FROM stocks WHERE symbol=%s", (selected_stock,))
                conn.commit()
            st.warning("Stock removed")
            st.rerun()
    else:
        st.info("Your database is empty. Add a stock symbol to get started.")
