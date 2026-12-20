"""Pytest configuration: load environment variables from .env file."""

import os
from pathlib import Path

import pytest
from dotenv import load_dotenv

# Load .env file from project root, but do NOT override existing env vars
# This prevents test settings from being overridden by .env values
project_root = Path(__file__).parent.parent.parent.parent
env_file = project_root / ".env"
if env_file.exists():
    # Load .env but don't override existing environment variables
    # This allows tests to set their own values
    load_dotenv(env_file, override=False)

# Also load .env.test if it exists (this should override .env for tests)
test_env = project_root / ".env.test"
if test_env.exists():
    load_dotenv(test_env, override=True)


@pytest.fixture(scope="session", autouse=True)
def setup_test_environment():
    """Ensure test environment is properly configured."""
    # Set test database URL if not already set
    if not os.environ.get("UGA_TEST_DATABASE_URL"):
        # Use the development database URL but with _test suffix
        dev_url = os.environ.get("UGA_DATABASE_URL", "")
        if dev_url and "universal_growth" in dev_url:
            test_url = dev_url.replace("universal_growth", "universal_growth_test")
            os.environ["UGA_TEST_DATABASE_URL"] = test_url

    # Set test Redis URL if not already set
    if not os.environ.get("UGA_TEST_REDIS_URL"):
        os.environ["UGA_TEST_REDIS_URL"] = os.environ.get("UGA_REDIS_URL", "")

    # Ensure test environment doesn't use production Ollama settings
    # Tests should use mock provider by default
    os.environ.setdefault("UGA_MODEL_PROVIDER", "mock")
    # Reply classification refinement must never call a live model in
    # tests — deterministic rules only.
    os.environ["UGA_OUTREACH_REPLY_MODEL_ENABLED"] = "false"
    # The supervised live-test allow-list must not restrict test sends.
    os.environ["UGA_OUTREACH_TEST_ALLOWLIST"] = ""

    yield
