import streamlit as st
import pymysql
from database import get_connection
from utils import validate_email, validate_aadhar, validate_pan, validate_ifsc, hash_password, check_password, validate_mobile
from market_data import sync_all_stocks
from datetime import datetime

def show_login_page():
    with st.form("login_form"):
        st.subheader("User Login")
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        
        if st.form_submit_button("Login", use_container_width=True):
            conn = get_connection()
            c = conn.cursor()

            # Fetch username, hashed password, and status
            c.execute(
                "SELECT username, password, status FROM users WHERE email=%s",
                (email,)
            )
            user = c.fetchone()

            if not user:
                st.error("Invalid credentials")
                conn.close()
            else:
                username, stored_password, status = user

                # CHECK 1 — Suspension block
                if status == "SUSPENDED":
                    st.error("🚫 Your account has been suspended by admin.")
                    conn.close()
                    st.stop()

                # CHECK 2 — Password verification
                if check_password(password, stored_password):
                    with st.spinner("🔄 Synchronizing Market Data..."):
                        sync_all_stocks(conn)

                    st.session_state.update({
                        "logged_in": True,
                        "user_email": email,
                        "user_name": username
                    })

                    conn.close()
                    st.rerun()
                else:
                    st.error("Invalid credentials")
                    conn.close()

def show_signup_page():
    st.subheader("Create Account (KYC Required)")
    
    # --- STEP 1: BASIC DETAILS ---
    u_col1, u_col2 = st.columns(2)
    username = u_col1.text_input("Username")
    email = u_col2.text_input("Email")
    password = st.text_input("Password (min 6 chars)", type="password")
    
    p_col1, p_col2, p_col3 = st.columns(3)
    phone = p_col1.text_input("Phone Number")
    gender = p_col2.selectbox("Gender", ["Male", "Female", "Other"])
    dob = p_col3.date_input("Date of Birth", 
                            min_value=datetime(1940, 1, 1), 
                            max_value=datetime.now(),
                            value=datetime(2000, 1, 1))
    
    i_col1, i_col2 = st.columns(2)
    aadhar = i_col1.text_input("Aadhar (12 Digits)")
    pan = i_col2.text_input("PAN (e.g. ABCDE1234F)")

    # --- AGE CALCULATION ---
    today = datetime.now().date()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

    if age < 18:
        st.error(f"You are only {age} years old. You are not Eligible to trade.")
    else:
        # --- STEP 2: BANK DETAILS (Only shows if 18+) ---
        st.success("You are eligible! Please provide your banking details.")
        st.write("---")
        st.caption("Bank Details for Settlements")
        
        b_col1, b_col2, b_col3 = st.columns(3)
        bank_name = b_col1.text_input("Bank Name")
        account_no = b_col2.text_input("Account Number")
        ifsc_code = b_col3.text_input("IFSC Code")

        # Submit button only appears for eligible users
        if st.button("Register & Complete KYC", use_container_width=True):
            # Validations
            if not validate_email(email):
                st.error("Invalid email format.")
            elif len(password) < 6:
                st.error("Password must be at least 6 characters.")
            elif not validate_aadhar(aadhar):
                st.error("Invalid Aadhar format (12 digits required).")
            elif not validate_pan(pan):
                st.error("Invalid PAN format.")
            elif not validate_ifsc(ifsc_code):
                st.error("Invalid IFSC code.")
            elif not validate_mobile(phone):
                st.error("Please enter a valid 10-digit mobile number starting with 6-9.")
            elif not account_no.isdigit():
                st.error("Account number should only contain digits.")
            elif not bank_name or not account_no or not ifsc_code:
                st.error("Please fill all banking details.")
            else:
                try:
                    conn = get_connection()
                    c = conn.cursor()

                    # ✅ STEP 1 — CHECK PAN FIRST
                    c.execute("SELECT email, status FROM users WHERE pan=%s", (pan.upper(),))
                    pan_record = c.fetchone()

                    # 🚫 PAN exists & suspended → block signup completely
                    if pan_record and pan_record[1] == "SUSPENDED":
                        st.error("🚫 This PAN is linked to a suspended account. You cannot register again.")
                        conn.close()
                        st.stop()

                    # 🚫 PAN exists & active → already registered
                    if pan_record:
                        st.error("This PAN is already registered with another account.")
                        conn.close()
                        st.stop()

                    # ✅ STEP 2 — CHECK EMAIL
                    c.execute("SELECT email FROM users WHERE email=%s", (email,))
                    email_record = c.fetchone()

                    if email_record:
                        st.error("This email is already registered. Please login instead.")
                        conn.close()
                        st.stop()

                    # ✅ STEP 3 — INSERT NEW USER
                    query = """
                        INSERT INTO users (
                            email, username, password, aadhar, pan, 
                            phone, gender, dob, bank_name, account_no, ifsc_code, balance
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0.0)
                    """

                    c.execute(query, (
                        email, username, hash_password(password), aadhar, pan.upper(),
                        phone, gender, dob, bank_name, account_no, ifsc_code.upper()
                    ))

                    conn.commit()
                    conn.close()

                    st.success("Registration successful! You can now switch to Login.")
                
                except pymysql.err.IntegrityError:
                    st.error("This email is already registered.")
