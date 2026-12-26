"""All settings come from environment variables (the "keys" in Render)."""
import os
import secrets


class Config:
    def __init__(self, **override):
        on_render = bool(os.environ.get("RENDER"))
        self.ON_RENDER = on_render
        self.SECRET_KEY = os.environ.get("SECRET_KEY", "")
        self.DATABASE_URL = os.environ.get("DATABASE_URL", "")
        self.ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin").strip().lower()
        self.ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
        self.DEMO_DATA = os.environ.get("DEMO_DATA", "false").lower() in ("1", "true", "yes")
        self.DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "")
        self.SHOW_DEMO_LOGINS = os.environ.get("SHOW_DEMO_LOGINS", "false").lower() in ("1", "true", "yes")
        self.SESSION_COOKIE_HTTPONLY = True
        self.SESSION_COOKIE_SAMESITE = "Lax"
        self.SESSION_COOKIE_SECURE = on_render
        self.PERMANENT_SESSION_LIFETIME = 60 * 60 * 24 * 14
        self.MAX_CONTENT_LENGTH = 6 * 1024 * 1024
        self.MAX_FORM_PARTS = 5000
        self.MAX_FORM_MEMORY_SIZE = 2 * 1024 * 1024
        # Identity check. FILE_KEY encrypts photos, IDs and CVs: if it is lost, they cannot be opened.
        self.REQUIRE_ID = os.environ.get("REQUIRE_ID", "true").lower() in ("1", "true", "yes")
        self.FILE_KEY = os.environ.get("FILE_KEY", "")
        self.SIGHTENGINE_USER = os.environ.get("SIGHTENGINE_USER", "")
        self.SIGHTENGINE_SECRET = os.environ.get("SIGHTENGINE_SECRET", "")
        self.AI_LIMIT = float(os.environ.get("AI_LIMIT", "0.5"))
        # SMS (Africa's Talking). Without keys no code is sent and no phone check is asked.
        self.AT_USERNAME = os.environ.get("AT_USERNAME", "")
        self.AT_API_KEY = os.environ.get("AT_API_KEY", "")
        self.AT_SENDER = os.environ.get("AT_SENDER", "")
        self.SMS_PROVIDER = os.environ.get("SMS_PROVIDER", "") or ("africastalking" if self.AT_API_KEY else "off")
        # AI writing of CVs and letters (optional, costs money for each draft)
        self.AI_API_KEY = os.environ.get("AI_API_KEY", "")
        self.AI_MODEL = os.environ.get("AI_MODEL", "claude-haiku-5-5")
        # Calls. Without a TURN server, two phones on strict mobile networks may not reach each other.
        self.STUN_URL = os.environ.get("STUN_URL", "stun:stun.l.google.com:19302")
        self.TURN_URL = os.environ.get("TURN_URL", "")
        self.TURN_USER = os.environ.get("TURN_USER", "")
        self.TURN_PASSWORD = os.environ.get("TURN_PASSWORD", "")
        # Payments: momo, test or off. Off unless MoMo keys are set.
        self.MOMO_BASE_URL = os.environ.get("MOMO_BASE_URL", "https://sandbox.momodeveloper.mtn.com")
        self.MOMO_ENVIRONMENT = os.environ.get("MOMO_ENVIRONMENT", "sandbox")
        self.MOMO_SUBSCRIPTION_KEY = os.environ.get("MOMO_SUBSCRIPTION_KEY", "")
        self.MOMO_API_USER = os.environ.get("MOMO_API_USER", "")
        self.MOMO_API_KEY = os.environ.get("MOMO_API_KEY", "")
        self.PAYMENTS = os.environ.get("PAYMENTS", "") or ("momo" if self.MOMO_API_KEY else "off")
        self.PRICES = {7: int(os.environ.get("PRICE_7", "2000")), 30: int(os.environ.get("PRICE_30", "6000"))}
        self.PRICE_PREMIUM = int(os.environ.get("PRICE_PREMIUM", "10000"))
        if on_render and self.PAYMENTS == "test":
            self.PAYMENTS = "off"  # test payments give things away, so never online
        for key, value in override.items():
            setattr(self, key, value)
        if on_render:
            # Render's disk is wiped on every restart, so a missing database must stop the start.
            for key in ("SECRET_KEY", "DATABASE_URL", "ADMIN_PASSWORD", "FILE_KEY"):
                if not getattr(self, key):
                    raise RuntimeError(f"Add the key {key} in Render > Environment, then deploy again.")
        self.SECRET_KEY = self.SECRET_KEY or secrets.token_hex(32)
        self.DATABASE_URL = self.DATABASE_URL or "sqlite:///ingazi.db"
        self.FILE_KEY = self.FILE_KEY or self.SECRET_KEY  # local testing only; Render must set FILE_KEY
