import hashlib
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, AliasChoices, field_validator, model_validator
from functools import lru_cache
from typing import List
import dotenv

dotenv.load_dotenv()

MAINNET_RPC_URL = "https://api.mainnet-beta.solana.com"
DEVNET_RPC_URL = "https://api.devnet.solana.com"
MAINNET_USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
MAINNET_USDT_MINT = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
DEVNET_USDC_MINT = "4zMMC9srt5Ri5X14GAgXhaHii3GnPAEERYPJgZJDncDU"
NATIVE_SOL_MINT = "So11111111111111111111111111111111111111112"


class Settings(BaseSettings):

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="allow",
    )

    PORT: int = Field(default=8000)
    DATABASE_URL: str = Field(validation_alias=AliasChoices("DATABASE_URL_DEV", "DATABASE_URL"))
    SQL_ECHO: bool = Field(default=False)
    SOLANA_NETWORK: str = Field(default="mainnet-beta")
    SOLANA_RPC_URL: str = Field(default="")
    USDC_MINT: str = Field(default="")
    USDT_MINT: str = Field(default="", validation_alias=AliasChoices("USDT_MINT", "SOLANA_USDT_MINT"))
    SOL_MINT: str = Field(default=NATIVE_SOL_MINT)

    @model_validator(mode="after")
    def _resolve_solana_network_defaults(self) -> "Settings":
        raw = (self.SOLANA_NETWORK or "").strip().lower()
        if raw in ("", "mainnet", "mainnet-beta"):
            self.SOLANA_NETWORK = "mainnet-beta"
            if not (self.SOLANA_RPC_URL or "").strip():
                self.SOLANA_RPC_URL = MAINNET_RPC_URL
            if not (self.USDC_MINT or "").strip():
                self.USDC_MINT = MAINNET_USDC_MINT
            if not (self.USDT_MINT or "").strip():
                self.USDT_MINT = MAINNET_USDT_MINT
        elif raw == "devnet":
            self.SOLANA_NETWORK = "devnet"
            if not (self.SOLANA_RPC_URL or "").strip():
                self.SOLANA_RPC_URL = DEVNET_RPC_URL
            if not (self.USDC_MINT or "").strip():
                self.USDC_MINT = DEVNET_USDC_MINT
        else:
            raise ValueError("SOLANA_NETWORK must be 'mainnet-beta', 'mainnet', or 'devnet'")
        if not (self.SOL_MINT or "").strip():
            self.SOL_MINT = NATIVE_SOL_MINT
        return self

    @property
    def is_mainnet(self) -> bool:
        return self.SOLANA_NETWORK == "mainnet-beta"

    @property
    def known_usdc_mints(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys((self.USDC_MINT, MAINNET_USDC_MINT, DEVNET_USDC_MINT)))

    @property
    def known_usdt_mints(self) -> tuple[str, ...]:
        return (self.USDT_MINT,) if self.USDT_MINT else ()
    RATE_NGN_PER_SOL: float | None = Field(default=None)
    RATE_NGN_PER_USDC: float | None = Field(default=None)
    RATE_NGN_PER_USDT: float | None = Field(default=None)
    
    ALLOWED_ORIGINS: str = Field(
        default="http://localhost:5173,http://localhost:3000,https://yourveil.vercel.app,https://www.yourveil.xyz,https://yourveil.xyz,https://admin.yourveil.xyz"
    )
    
    WASENDER_API_KEY: str | None = Field(default=None)
    TWILIO_ACCOUNT_SID: str | None = Field(default=None)
    TWILIO_AUTH_TOKEN: str | None = Field(default=None)
    TWILIO_CONTENT_SID: str | None = Field(default=None)
    WEBHOOK_PUBLIC_URL: str | None = Field(default=None)
    FRONTEND_URL: str = Field(default="https://yourveil.xyz")
    TWILIO_WHATSAPP_FROM: str | None = Field(default=None)
    TWILIO_SANDBOX_JOIN_CODE: str | None = Field(default=None)
    WHATSAPP_DEMO_MODE: str = Field(default="false")
    WHATSAPP_DEMO_MAX_NUMBERS: int = Field(default=10, ge=0)
    WHATSAPP_DEMO_MERCHANT_WALLET: str | None = Field(default=None)
    WHATSAPP_VERIFY_TOKEN: str | None = Field(default=None)
    WHATSAPP_APP_SECRET: str | None = Field(default=None)
    WHATSAPP_ACCESS_TOKEN: str | None = Field(default=None)
    WHATSAPP_PHONE_NUMBER_ID: str | None = Field(default=None)
    WHATSAPP_BUSINESS_PHONE_NUMBER: str | None = Field(default=None)
    WHATSAPP_PAYMENT_METHODS: str = Field(default="usdc,fossapay")
    WHATSAPP_PRIVATE_PAYMENTS: bool = Field(default=False)
    WHATSAPP_DECISION_RECORDS_ENABLED: bool = Field(default=False)
    WHATSAPP_DECISION_RECORDS_STORE_TEXT: bool = Field(default=False)
    WHATSAPP_DECISION_RECORD_KEY: str | None = Field(default=None)
    WHATSAPP_PAYMENT_RECEIVED_TEMPLATE: str | None = Field(default=None)
    JWT_SECRET: str = Field(..., min_length=32)
    ADMIN_JWT_SECRET: str | None = Field(default=None)
    ADMIN_SEED_WALLETS: str = Field(default="")
    ADMIN_BOOTSTRAP_EMAIL: str | None = Field(default=None)
    ADMIN_BOOTSTRAP_PASSWORD: str | None = Field(default=None)
    ADMIN_ALLOWED_ORIGINS: str = Field(
        default="http://localhost:5174,http://localhost:4174,https://admin.yourveil.xyz"
    )
    ADMIN_REFUND_DUAL_APPROVAL_THRESHOLD_NGN: int = Field(default=10000, ge=0)
    ADMIN_ACCESS_TOKEN_MINUTES: int = Field(default=15, ge=1)
    ADMIN_REFRESH_TOKEN_DAYS: int = Field(default=7, ge=1)
    FOSSAPAY_API_KEY: str = Field(...)
    FOSSAPAY_SECRET:str =Field(...)
    FOSSAPAY_WEBHOOK_SECRET:str = Field(...)
    FOSSAPAY_BASE_URL:str = Field(default="https://api-production.fossapay.com")
    PAJCASH_APIKEY: str | None = Field(default=None)
    PAJCASH_BASE_URL: str = Field(default="https://api.paj.cash")
    PAJCASH_WEBHOOK_SECRET: str | None = Field(default=None)
    GEMINI_API_KEY: str | None = Field(
        default=None,
        validation_alias=AliasChoices("GEMINI_API_KEY", "GEMINI_APIKEY"),
    )
    GEMINI_MODEL: str = Field(default="gemini-3.5-flash-lite")
    CLOUDINARY_CLOUD_NAME: str | None = Field(default=None)
    CLOUDINARY_API_KEY: str | None = Field(default=None)
    CLOUDINARY_API_SECRET: str | None = Field(default=None)
    CLOUDINARY_UPLOAD_FOLDER: str = Field(default="veil/historical-tellers")
    TELLER_MAX_UPLOAD_BYTES: int = Field(default=2 * 1024 * 1024, ge=1024)
    TELLER_RETENTION_DAYS: int = Field(default=1, ge=1)
    TELLER_OCR_ENABLED: bool = Field(default=True)
    TELLER_TESSERACT_CMD: str | None = Field(default=None)
    RESEND_API_KEY: str | None = Field(default=None)
    EMAIL_FROM: str = Field(default="Veil <noreply@yourveil.xyz>")
    PRIVY_APP_ID: str | None = Field(default=None)
    PRIVY_APP_SECRET: str | None = Field(default=None)
    PRIVY_API_BASE_URL: str = Field(default="https://api.privy.io/v1")
    VEIL_TREASURY_PROGRAM_ID: str | None = Field(default=None)

    @field_validator("WHATSAPP_PAYMENT_METHODS", mode="before")
    @classmethod
    def _normalize_whatsapp_payment_methods(cls, value: str) -> str:
        if not isinstance(value, str):
            raise ValueError("WHATSAPP_PAYMENT_METHODS must be a comma-separated string")
        methods = {method.strip().lower() for method in value.split(",") if method.strip()}
        if "usdc" not in methods or methods - {"usdc", "fossapay"}:
            raise ValueError(
                "WHATSAPP_PAYMENT_METHODS must include usdc and may also include fossapay"
            )
        return ",".join(method for method in ("usdc", "fossapay") if method in methods)

    @model_validator(mode="after")
    def _validate_whatsapp_payment_settings(self) -> "Settings":
        if self.WHATSAPP_PRIVATE_PAYMENTS and "fossapay" in self.whatsapp_payment_methods:
            raise ValueError(
                "Private WhatsApp payments cannot offer FossaPay; set "
                "WHATSAPP_PAYMENT_METHODS=usdc"
            )
        return self

    @property
    def whatsapp_payment_methods(self) -> frozenset[str]:
        return frozenset(self.WHATSAPP_PAYMENT_METHODS.split(","))

    @property
    def effective_admin_jwt_secret(self) -> str:
        raw = (self.ADMIN_JWT_SECRET or "").strip()
        if len(raw) >= 32:
            return raw
        return hashlib.sha256(f"veil-admin-domain:{self.JWT_SECRET}".encode("utf-8")).hexdigest()

    @property
    def admin_seed_wallets_list(self) -> List[str]:
        return [w.strip() for w in self.ADMIN_SEED_WALLETS.split(",") if w.strip()]

    @property
    def admin_allowed_origins_list(self) -> List[str]:
        return [o.strip() for o in self.ADMIN_ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def allowed_origins_list(self) -> List[str]:
        origins = [origin.strip() for origin in self.ALLOWED_ORIGINS.split(",") if origin.strip()]
        for origin in (
            "https://yourveil.vercel.app",
            "https://www.yourveil.xyz",
            "https://yourveil.xyz",
            *self.admin_allowed_origins_list,
        ):
            if origin not in origins:
                origins.append(origin)
        return origins


settings = Settings()
