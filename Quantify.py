import streamlit as st
import pandas as pd
from datetime import datetime
from database import get_connection
from market_data import sync_all_stocks
from auth_pages import show_login_page, show_signup_page
from app_pages import (
    show_dashboard, show_live_market, show_watchlist, 
    show_portfolio, show_history, show_add_funds, show_news,
    show_admin_dashboard, show_leaderboard, show_transaction_inspector, show_manage_stocks
)
from market_data import process_pending_limit_orders

# ==========================================
# STREAMLIT CONFIG
# ==========================================
st.set_page_config(page_title="Quantify", page_icon="📈", layout="wide")

if "logged_in" not in st.session_state:
    st.session_state.update({
        "logged_in": False,
        "user_email": None,
        "user_name": None
    })

# ==========================================
# AUTHENTICATION / LANDING PAGE
# ==========================================
if not st.session_state["logged_in"]:
    st.markdown("<h1 style='text-align: center;'>📈 Quantify</h1>", unsafe_allow_html=True)
    st.write("---")

    col1, col2, col3 = st.columns([1, 2, 1])
    
    with col2:
        auth_mode = st.selectbox("Welcome! Please select:", ["Login", "Sign Up"])

        if auth_mode == "Login":
            show_login_page()
        elif auth_mode == "Sign Up":
            show_signup_page()

# ==========================================
# MAIN APPLICATION
# ==========================================
else:
    conn = get_connection()
    process_pending_limit_orders(conn)
    
    if st.session_state["user_email"] != 'admin@quantify.com':
        st.sidebar.title(f"Hello, {st.session_state['user_name']}")
        menu_options = ["Dashboard", "Live Market & Trade", "Watchlist", "Portfolio", "History", "Add Funds", "News"]

        if "menu_choice" not in st.session_state or st.session_state.menu_choice not in menu_options:
            st.session_state.menu_choice = "Dashboard"

        current_index = menu_options.index(st.session_state.menu_choice)
        st.session_state.menu_choice = st.sidebar.radio("Navigation", menu_options, index=current_index)
        menu = st.session_state.menu_choice

        if st.sidebar.button("Logout"):
            st.session_state["logged_in"] = False
            st.rerun()

        if menu == "Dashboard":
            show_dashboard(conn, st.session_state["user_email"])
        elif menu == "Live Market & Trade":
            show_live_market(conn, st.session_state["user_email"])
        elif menu == "Watchlist":
            show_watchlist(conn, st.session_state["user_email"])
        elif menu == "Portfolio":
            show_portfolio(conn, st.session_state["user_email"])
        elif menu == "History":
            show_history(conn, st.session_state["user_email"])
        elif menu == "Add Funds":
            show_add_funds(conn, st.session_state["user_email"])
        elif menu == "News":
            show_news()

    else:
        st.sidebar.title("Hello, Admin")
        menu_options = ["Dashboard", "Leaderboard", "Transactions", "Manage stocks"]

        if "menu_choice" not in st.session_state or st.session_state.menu_choice not in menu_options:
            st.session_state.menu_choice = "Dashboard"

        current_index = menu_options.index(st.session_state.menu_choice)
        st.session_state.menu_choice = st.sidebar.radio("Navigation", menu_options, index=current_index)
        menu = st.session_state.menu_choice

        if st.sidebar.button("Logout"):
            st.session_state["logged_in"] = False
            st.rerun()

        if menu == "Dashboard":
            show_admin_dashboard(conn)
        elif menu == "Leaderboard":
            show_leaderboard(conn)
        elif menu == "Transactions":
            show_transaction_inspector(conn)
        elif menu == "Manage stocks":
            show_manage_stocks(conn)
    
    conn.close()