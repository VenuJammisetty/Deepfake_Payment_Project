import re
import hashlib
import datetime
from werkzeug.security import generate_password_hash, check_password_hash


def hash_pw(pw):
    return generate_password_hash(pw)


def verify_pw(pw, stored_hash):
    if not stored_hash:
        return False
    if len(stored_hash) == 64 and re.fullmatch(r"[0-9a-f]{64}", stored_hash):
        return hashlib.sha256(pw.encode()).hexdigest() == stored_hash
    return check_password_hash(stored_hash, pw)


def validate_pan(pan):
    return bool(re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", pan.strip().upper()))


def mask_pan(pan):
    p = pan.strip().upper()
    return f"{p[:2]}•••••{p[-2:]}" if len(p) == 10 else "••••••••••"


def validate_age_18_plus(dob_str):
    try:
        dob = datetime.datetime.strptime(dob_str.strip(), "%Y-%m-%d").date()
    except ValueError:
        return False, "Invalid Date of Birth format."
    today = datetime.date.today()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if age < 18:
        return False, "You must be at least 18 years old to open a payment account."
    if age > 100:
        return False, "Please enter a valid Date of Birth."
    return True, "OK"


def validate_pin(pin):
    if not re.fullmatch(r"\d{4}", pin):
        return False, "Security PIN must be exactly 4 digits."
    weak_pins = {"0000", "1111", "2222", "3333", "4444", "5555", "6666", "7777", "8888", "9999", "1234", "4321", "1212"}
    if pin in weak_pins:
        return False, "Weak PIN rejected! Avoid repeated or sequential digits like 1234 or 0000."
    return True, "OK"


def luhn_check(card_number):
    digits = [int(d) for d in card_number if d.isdigit()]
    if len(digits) != 16:
        return False
    checksum = 0
    for i, d in enumerate(digits[::-1]):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return checksum % 10 == 0


def get_card_brand(card_number):
    digits = re.sub(r"\D", "", card_number)
    if digits.startswith("4"):
        return "Visa"
    if digits.startswith(("51", "52", "53", "54", "55")):
        return "Mastercard"
    if digits.startswith(("60", "65", "81", "82")):
        return "RuPay"
    return "Card"