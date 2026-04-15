"""
Salonline.com Scraper - Configuration Settings
"""

# Base URLs
BASE_URL = "https://www.salonline.com/en"
BRANDS_URL = f"{BASE_URL}/brands"

# Request settings
REQUEST_DELAY = 0.05  # Base delay between requests (seconds)
RANDOM_DELAY_FACTOR = 0.1  # Random ±10% variation
MAX_RETRIES = 3
RETRY_DELAY = 5  # Base retry delay (seconds), doubles with exponential backoff
REQUEST_TIMEOUT = 30  # Request timeout (seconds)

# Pagination
PRODUCTS_PER_PAGE = 24

# Output
OUTPUT_DIR = "output"
LOG_DIR = "logs"
PROGRESS_FILE = "progress.json"

# User-Agent rotation pool
USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
]

# Cookies file path
COOKIES_FILE = "config/cookies.json"
