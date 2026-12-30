from flask import Flask
from core.database import init_db
from routes.auth_routes import auth_bp
from routes.onboarding_routes import onboarding_bp
from routes.bank_routes import bank_bp
from routes.payment_routes import payment_bp
from routes.admin_routes import admin_bp

app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
app.secret_key = "securepay_ai_enterprise_2026"
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

init_db()

app.register_blueprint(auth_bp)
app.register_blueprint(onboarding_bp)
app.register_blueprint(bank_bp)
app.register_blueprint(payment_bp)
app.register_blueprint(admin_bp)

if __name__ == "__main__":
    print("Starting FraudShield AI Enterprise Server at http://127.0.0.1:5000 ...")
    app.run(host="127.0.0.1", port=5000, debug=False)