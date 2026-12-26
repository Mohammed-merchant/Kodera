"""Application settings loaded from environment variables and .env."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration. Secrets use SecretStr so they never print in logs."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["local", "staging", "production"] = "local"
    log_level: str = "INFO"
    public_base_url: str = "http://localhost:8000"

    database_url: str = "postgresql+asyncpg://app:app@localhost:5432/app"
    # Migrations run as the tables' owner; the app as a role row-level security applies to
    # (app/db/roles.py). Empty = use DATABASE_URL for both (local development).
    migrations_database_url: str = ""
    redis_url: str = "redis://localhost:6379/0"

    # Which carrier is active. Only that carrier's webhook and WebSocket routes answer.
    call_provider: Literal["twilio", "exotel"] = "exotel"

    # Exotel: Settings > API Settings in the Exotel dashboard.
    exotel_api_key: SecretStr = SecretStr("")
    exotel_api_token: SecretStr = SecretStr("")
    exotel_account_sid: str = ""
    exotel_phone_number: str = ""  # your ExoPhone
    # A second Exotel account whose Voicebot URL may carry its own key (e.g. while moving from an
    # old account to a new one). Accepted only for the WebSocket login.
    exotel_alt_api_key: SecretStr = SecretStr("")
    exotel_alt_api_token: SecretStr = SecretStr("")
    # Secret put in the Passthru URL as ?token=... (Exotel documents no webhook signature).
    exotel_webhook_secret: SecretStr = SecretStr("")
    # Optional comma-separated allowlist of Exotel source IPs (ask Exotel support for them).
    exotel_allowed_ips: str = ""

    twilio_account_sid: str = ""
    twilio_auth_token: SecretStr = SecretStr("")
    twilio_phone_number: str = ""
    # Off by default: calls only hear the greeting. Turn on to open the audio stream.
    twilio_stream_enabled: bool = False
    # Hard limit per call so a stuck call cannot burn the Twilio balance.
    # Outbound campaigns (app/services/campaigns.py). CALL_CAPACITY: calls this server takes at
    # once (the GPU's limit: 2 on a T4, 4 on an L4); OUTBOUND_MAX_CONCURRENT: how many of those
    # campaigns may use, so incoming calls always find a free line.
    call_capacity: int = Field(2, ge=1, le=100)
    outbound_max_concurrent: int = Field(1, ge=0, le=100)
    max_call_seconds: int = 420  # 7 min: a family booking takes several minutes

    llm_base_url: str = "http://localhost:8001/v1"
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = "qwen"  # one key (LLM_API_KEY) is used for the LLM, STT and TTS servers
    # A ceiling, not a target (replies stay short): booking 7 people in one tool call needs ~300.
    llm_max_tokens: int = 600
    stt_base_url: str = "http://localhost:8002/v1"
    tts_base_url: str = "http://localhost:8003/v1"

    # Staff dashboard at /dashboard. Empty password = the dashboard is switched off (404).
    dashboard_password: SecretStr = SecretStr("")
    dashboard_session_hours: int = 12
    # Super admin console (/console) and client dashboards (/app): one account per person.
    # The first owner is created at startup from these when no developer account exists yet
    # (or run: uv run python -m app.cli create-owner). Clear the password after the first start.
    # Signs the dashboards' access tokens (JWT). REQUIRED in production: 32+ random characters
    # (python -c "import secrets; print(secrets.token_urlsafe(48))"). Changing it signs
    # everyone out. Locally an empty value means a random secret per start.
    auth_secret: SecretStr = SecretStr("")
    # Call recordings and knowledge files (a Docker volume in production).
    storage_dir: str = "data/storage"
    # Encryption at rest of recordings, knowledge files and stored secrets (app/core/crypto.py).
    # 32 random bytes, URL-safe base64. Empty = not encrypted. Losing it loses that data.
    data_encryption_key: SecretStr = SecretStr("")
    # Online payments (app/services/billing.py). Test keys (rzp_test_...) need no KYC.
    # The webhook secret is the one typed when adding the webhook in the Razorpay dashboard.
    razorpay_key_id: str = ""
    razorpay_key_secret: SecretStr = SecretStr("")
    razorpay_webhook_secret: SecretStr = SecretStr("")
    # Outgoing e-mail (invitations, password resets, call notifications). Empty host = e-mails
    # are only logged. Port 587 uses STARTTLS, 465 uses TLS from the start.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from: str = "Kodera <no-reply@kodera.dev>"
    # Cost estimate per call minute, in paise, until real provider bills are imported
    # (PLAN.md decision 4). Shown in usage pages and statements.
    rate_telephony_per_min: int = 60
    rate_stt_per_min: int = 8
    rate_llm_per_min: int = 14
    rate_tts_per_min: int = 10
    access_token_minutes: int = 15
    # Automatic sign-out after this many minutes without using the dashboard (HIPAA automatic
    # logoff). The browser signs out on time; the server refuses a session not renewed for
    # access_token_minutes + this (a closed laptop). 0 = off.
    session_idle_minutes: int = Field(15, ge=0, le=720)
    refresh_token_days: int = 14
    # Where the dashboards live (links in invitation and password-reset e-mails).
    dashboard_base_url: str = "http://localhost:3000"
    platform_owner_email: str = ""
    platform_owner_password: SecretStr = SecretStr("")

    # Voice agent. False = old echo test (caller hears their own voice).
    voice_agent_enabled: bool = True
    agent_name: str = "Kodera"
    agent_greeting: str = "Hello, thank you for calling {clinic}. How can I help you today?"
    # Several doctors (Smart Hospital): name them all in the greeting. Off: the greeting stays
    # short and the agent names the doctors when the caller asks for an appointment.
    agent_greeting_names_doctors: bool = False
    agent_greeting_doctors: str = (
        "Hello, thank you for calling {clinic}. Our doctors are {doctors}. "
        "Which doctor would you like to see?"
    )
    # --- Where appointments live: "local" (our own table) or "calcom" (self-hosted Cal.diy). ---
    booking_backend: Literal["local", "calcom", "hms"] = "local"
    cal_api_url: str = "http://calcom-api:80"  # Cal.diy API v2, reached inside the Docker network
    cal_api_key: SecretStr = SecretStr("")  # Cal.diy: Settings > Developer > API keys (cal_...)
    cal_event_type_id: int = 0  # the "Consultation" event type in Cal.diy
    cal_webhook_secret: SecretStr = SecretStr("")  # same secret you give the Cal.diy webhook
    cal_public_url: str = ""  # e.g. https://cal.example.com (shown as a link on the dashboard)
    cal_booking_page: str = ""  # e.g. dr-sharma/consultation: the patients' booking page path
    # --- Smart Hospital Management System (BOOKING_BACKEND=hms): appointments live there. ---
    hms_api_url: str = ""  # e.g. https://smart-hospital-zixt.onrender.com/api
    hms_email: str = ""  # an ADMIN account used only by the voice agent
    hms_password: SecretStr = SecretStr("")
    hms_default_doctor: str = ""  # doctor id or name used when the caller names no doctor
    clinic_timezone_name: str = "Asia/Kolkata"  # IANA name; Cal.diy needs it, not just an offset
    clinic_phone_country_code: str = "+91"  # callers' numbers are sent to Cal.diy in E.164
    # --- Google Sheet copy of every booking (docs/google_sheet_apps_script.gs). Empty = off. ---
    google_sheet_url: str = ""  # the Apps Script web app URL (ends with /exec)
    google_sheet_secret: SecretStr = SecretStr("")  # same value as SECRET in the Apps Script
    # --- Google Calendar copy of every booking (docs/google_calendar.md). Empty token = off. ---
    google_client_id: str = ""  # OAuth client from Google Cloud (APIs & Services > Credentials)
    google_client_secret: SecretStr = SecretStr("")
    google_refresh_token: SecretStr = SecretStr("")  # from scripts/google_calendar_auth.py
    google_calendar_id: str = "primary"  # "primary" = the calendar of the account that allowed it

    # --- Clinic (the agent is the clinic's phone receptionist). EDIT THESE in .env. ---
    clinic_name: str = "City Care Clinic"
    clinic_doctor: str = "Dr. Sharma"
    clinic_address: str = "12 Main Road, near the bus stand"
    clinic_fees: str = "500 rupees for a consultation"
    # Weekdays the clinic is open: 0 = Monday ... 6 = Sunday.
    clinic_open_days: str = "0,1,2,3,4,5"
    # Consultation sessions, 24-hour HH:MM-HH:MM, comma separated.
    clinic_sessions: str = "10:00-13:00,17:00-20:00"
    clinic_slot_minutes: int = 15
    # Minutes ahead of UTC for the clinic's clock (India = 330).
    clinic_utc_offset_minutes: int = 330
    # After the caller pauses, how long to wait for them to continue before answering.
    # Speech-to-text takes longer than this anyway, so a small value costs no extra delay.
    agent_turn_wait_seconds: float = 0.25
    # Noise suppression (RNNoise) on the caller's audio. NOISE_KEEP: share of the original
    # sound mixed back in (0 = remove all background, 0.15 = about 16 dB quieter).
    noise_suppression: bool = True
    noise_keep: float = 0.15
    # Background voices (people near the caller, a TV): audio this many dB quieter than the
    # caller's own voice is turned down 30 dB before voice detection and speech-to-text.
    # Lower = stricter; too low cuts the caller's soft words.
    voice_gate: bool = True
    voice_gate_margin_db: float = 15.0
    # Hang up if nobody speaks for this long.
    agent_idle_seconds: int = 45

    @property
    def exotel_allowed_ip_list(self) -> list[str]:
        return [ip.strip() for ip in self.exotel_allowed_ips.split(",") if ip.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()
