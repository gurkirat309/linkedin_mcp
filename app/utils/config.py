"""
Configuration utility — loads environment variables from .env
"""
import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    """Centralised application settings pulled from environment variables."""

    APIFY_TOKEN: str = os.getenv("APIFY_TOKEN", "")
    APOLLO_API_KEY: str = os.getenv("APOLLO_API_KEY", "")

    # Apify actor for LinkedIn profile search (community, cookie-free)
    APIFY_ACTOR_ID: str = os.getenv(
        "APIFY_ACTOR_ID", "harvestapi~linkedin-profile-search"
    )

    # Timeouts (seconds)
    APIFY_TIMEOUT: int = int(os.getenv("APIFY_TIMEOUT", "300"))
    APIFY_POLL_INTERVAL: int = int(os.getenv("APIFY_POLL_INTERVAL", "5"))
    APOLLO_TIMEOUT: int = int(os.getenv("APOLLO_TIMEOUT", "30"))

    # Batching
    APOLLO_BATCH_SIZE: int = int(os.getenv("APOLLO_BATCH_SIZE", "5"))

    def validate(self) -> None:
        """Raise if critical keys are missing."""
        missing = []
        if not self.APIFY_TOKEN:
            missing.append("APIFY_TOKEN")
        if not self.APOLLO_API_KEY:
            missing.append("APOLLO_API_KEY")
        if missing:
            raise EnvironmentError(
                f"Missing required environment variables: {', '.join(missing)}"
            )


settings = Settings()
