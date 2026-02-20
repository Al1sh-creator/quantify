import re
import bcrypt
import os
from datetime import datetime

def validate_email(email):
    return re.match(r'^[^@]+@[^@]+\.[^@]+$', email)

def validate_aadhar(aadhar):
    return bool(re.match(r'^\d{12}$', aadhar))

def validate_pan(pan):
    return bool(re.match(r'^[A-Z]{5}[0-9]{4}[A-Z]{1}$', pan.upper()))

def validate_ifsc(ifsc):
    return bool(re.match(r'^[A-Z]{4}0[A-Z0-9]{6}$', ifsc.upper()))

def hash_password(password):
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

def check_password(password, hashed):
    return bcrypt.checkpw(password.encode(), hashed.encode())

def validate_mobile(mobile):
    """
    Validates a 10-digit Indian mobile number.
    """
    return bool(re.match(r'^[6-9]\d{9}$', str(mobile)))

def save_trade_to_file(email, stock, qty, price, action, order_type, brokerage):
    # Folder to store logs
    folder = "trade_logs"
    os.makedirs(folder, exist_ok=True)

    # Safe filename (replace @ and .)
    safe_email = email.replace("@","_").replace(".","_")
    file_path = os.path.join(folder, f"{safe_email}.txt")

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    line = (
        f"{now} | {action} | {stock} | Qty: {qty} | "
        f"Price: ₹{price:.2f} | Brokerage: ₹{brokerage:.2f} | Type: {order_type}\n"
    )

    with open(file_path, "a", encoding="utf-8") as f:
        f.write(line)
