import yfinance as yf
import pandas as pd
import pytz
import feedparser
from datetime import datetime

def get_live_exchange_price(symbol):
    """
    Fetch LIVE NSE price from exchange
    """
    try:
        # Auto-handle suffix if missing
        ticker_sym = symbol if "." in symbol else f"{symbol}.NS"
        ticker = yf.Ticker(ticker_sym)

        # Get the latest 1-minute interval data
        data = ticker.history(period="1d", interval="1m")

        if data.empty:
            return None, None

        # Extract Last Traded Price as a float
        ltp_val = data['Close'].iloc[-1]
        
        if pd.isna(ltp_val):
            return None, None
            
        ltp = float(round(ltp_val, 2))

        # Exchange timestamp
        ist = pytz.timezone("Asia/Kolkata")
        last_time = data.index[-1].tz_convert(ist)

        return ltp, last_time.strftime("%I:%M:%S %p")

    except Exception as e:
        print(f"Live price error for {symbol}: {e}")
        return None, None

def fetch_stock_data(ticker):
    """Accurately fetch Open and Prev Close using history"""
    try:
        # Auto-add .NS if missing and not already a global ticker
        if not ticker.endswith(".NS") and not ticker.endswith(".BO") and len(ticker) <= 5:
            search_ticker = f"{ticker}.NS"
        else:
            search_ticker = ticker
            
        stock = yf.Ticker(search_ticker)
        hist = stock.history(period="5d")
        
        if len(hist) < 2:
            return None

        today_open = round(float(hist['Open'].iloc[-1]), 2)
        prev_close = round(float(hist['Close'].iloc[-2]), 2)
        
        # Metadata
        info = stock.info
        processed_ticker = ticker[:-3] if ticker.endswith(".NS") or ticker.endswith(".BO") else ticker

        return {
            'symbol': processed_ticker.upper(),
            'company_name': info.get('longName', processed_ticker),
            'category': info.get('sector', 'N/A'),
            'prev_close': prev_close,
            'today_open': today_open
        }
    except Exception as e:
        print(f"Error fetching stock data for {ticker}: {e}")
        return None

def sync_all_stocks(conn):
    """Fetch all stocks from DB and update their prices"""
    c = conn.cursor()
    c.execute("SELECT symbol FROM stocks")
    symbols = c.fetchall()
    
    for (sym,) in symbols:
        data = fetch_stock_data(sym)
        if data:
            c.execute("""
                UPDATE stocks 
                SET today_open=%s, prev_close=%s, company_name=%s
                WHERE symbol=%s
            """, (data['today_open'], data['prev_close'], data['company_name'], sym))
    conn.commit()

def fetch_nse_news(limit):
    urls = ["https://in.investing.com/rss/news_25.rss"]
    news = []
    for url in urls:
        feed = feedparser.parse(url)
        for e in feed.entries:
            news.append({
                "title": e.title,
                "summary": e.get("summary",""),
                "link": e.link
            })
    return news[:limit]

def get_intraday_data(symbol):
    """
    Fetch reliable intraday data. 
    """
    try:
        ticker = symbol
        if "." not in ticker:
            ticker = f"{symbol}.NS" 

        stock = yf.Ticker(ticker)
        df = stock.history(period="5d", interval="5m")

        if df.empty:
            return None

        df.reset_index(inplace=True)

        if 'Date' in df.columns:
            df = df.rename(columns={'Date': 'Datetime'})

        df['JustDate'] = df['Datetime'].dt.date
        last_trading_day = df['JustDate'].max()
        final_df = df[df['JustDate'] == last_trading_day]

        return final_df

    except Exception as e:
        print(f"Error fetching chart data: {e}")
        return None

def add_stock_to_db(ticker, conn):
    """Add a stock to database using yfinance data"""
    stock_data = fetch_stock_data(ticker)
    
    if stock_data:
        try:
            c = conn.cursor()
            c.execute("""
                INSERT INTO stocks (symbol, company_name, category, prev_close, today_open)
                VALUES (%s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                company_name=%s, category=%s, prev_close=%s, today_open=%s
            """, (
                stock_data['symbol'],
                stock_data['company_name'],
                stock_data['category'],
                stock_data['prev_close'],
                stock_data['today_open'],
                stock_data['company_name'],
                stock_data['category'],
                stock_data['prev_close'],
                stock_data['today_open']
            ))
            conn.commit()
            return True
        except Exception as e:
            import streamlit as st
            st.error(f"Database error: {str(e)}")
            return False
    return False

def process_pending_limit_orders(conn):
    c = conn.cursor()
    # Fetch all pending orders across all users
    c.execute("SELECT id, email, symbol, qty, action, order_type, trigger_price FROM transactions WHERE status='PENDING'")
    pending_orders = c.fetchall()

    for order in pending_orders:
        oid, email, symbol, qty, action, o_type, t_price = order
        current_price, _ = get_live_exchange_price(symbol)
        
        if current_price is None: 
            continue

        # Logic: Does the market price satisfy the trigger?
        should_execute = False
        if "BUY" in o_type and current_price <= t_price:
            should_execute = True
        elif "SELL" in o_type and current_price >= t_price:
            should_execute = True
        elif o_type == "STOP-LOSS" and current_price <= t_price:
            should_execute = True
            
        if should_execute:
            total_val = current_price * qty
            COMMISSION_FLAT = 20.0
            COMMISSION_PCT = 0.0005
            brokerage = max(COMMISSION_FLAT, total_val * COMMISSION_PCT)

            if action == "BUY":
                c.execute("SELECT balance FROM users WHERE email=%s", (email,))
                user_bal = c.fetchone()[0]
                grand_total = total_val + brokerage
                
                if user_bal >= grand_total:
                    c.execute("UPDATE users SET balance = balance - %s WHERE email=%s", (grand_total, email))
                    c.execute("UPDATE users SET balance = balance + %s WHERE email='admin@quantify.com'", (brokerage,))
                    c.execute("UPDATE transactions SET status='COMPLETE', price=%s WHERE id=%s", (current_price, oid))
            
            elif action == "SELL":
                user_receives = total_val - brokerage
                c.execute("UPDATE users SET balance = balance + %s WHERE email=%s", (user_receives, email))
                c.execute("UPDATE users SET balance = balance + %s WHERE email='admin@quantify.com'", (brokerage,))
                c.execute("UPDATE transactions SET status='COMPLETE', price=%s WHERE id=%s", (current_price, oid))
            
            conn.commit()
