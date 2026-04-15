"""
Utility functions: logging, retry logic, delay management, progress tracking.
"""

import logging
import os
import random
import time
import json
from datetime import datetime
from functools import wraps

from config.settings import (
    REQUEST_DELAY,
    RANDOM_DELAY_FACTOR,
    MAX_RETRIES,
    RETRY_DELAY,
    LOG_DIR,
    PROGRESS_FILE,
)


def setup_logging(level=logging.INFO):
    """Configure logging to both console and file."""
    os.makedirs(LOG_DIR, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    log_file = os.path.join(LOG_DIR, f"scraper_{timestamp}.log")
    
    # Create formatters
    console_fmt = logging.Formatter(
        "%(asctime)s │ %(levelname)-7s │ %(message)s",
        datefmt="%H:%M:%S",
    )
    file_fmt = logging.Formatter(
        "%(asctime)s │ %(levelname)-7s │ %(name)s │ %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(console_fmt)
    console_handler.setLevel(level)
    
    # File handler
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(file_fmt)
    file_handler.setLevel(logging.DEBUG)
    
    # Root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)
    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)
    
    logging.info(f"Log dosyası: {log_file}")
    return root_logger


def smart_delay(base_delay=None):
    """Apply a randomized delay between requests to avoid detection."""
    if base_delay is None:
        base_delay = REQUEST_DELAY
    
    # Add random variation: delay * (1 ± RANDOM_DELAY_FACTOR)
    min_delay = base_delay * (1 - RANDOM_DELAY_FACTOR)
    max_delay = base_delay * (1 + RANDOM_DELAY_FACTOR)
    actual_delay = random.uniform(min_delay, max_delay)
    
    time.sleep(actual_delay)

_consecutive_429 = 0

def adaptive_delay(response_status=200):
    """Adaptive delay for rate limiting handling."""
    global _consecutive_429
    if response_status == 429:
        _consecutive_429 += 1
        wait = min(30, 2 ** _consecutive_429)
        logging.warning(f"Rate limit! {wait}s bekleniyor...")
        time.sleep(wait)
    else:
        _consecutive_429 = max(0, _consecutive_429 - 1)


def retry_on_failure(max_retries=None, retry_delay=None):
    """
    Decorator: retry a function on exception with exponential backoff.
    
    Usage:
        @retry_on_failure(max_retries=3)
        def fetch_page(url):
            ...
    """
    if max_retries is None:
        max_retries = MAX_RETRIES
    if retry_delay is None:
        retry_delay = RETRY_DELAY
    
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(1, max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    if attempt < max_retries:
                        wait = retry_delay * (2 ** (attempt - 1))  # exponential backoff
                        logging.warning(
                            f"Deneme {attempt}/{max_retries} başarısız: {e}. "
                            f"{wait:.1f}s sonra tekrar deneniyor..."
                        )
                        time.sleep(wait)
                    else:
                        logging.error(
                            f"Tüm denemeler başarısız ({max_retries}x): {e}"
                        )
            raise last_exception
        return wrapper
    return decorator


# ──────────────────────────────────────────────
# Progress / Checkpoint Management
# ──────────────────────────────────────────────

def load_progress():
    """Load progress from checkpoint file."""
    if os.path.exists(PROGRESS_FILE):
        try:
            with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError) as e:
            logging.warning(f"Progress dosyası okunamadı: {e}")
    
    return {
        "completed_brands": [],
        "current_brand": None,
        "completed_products": [],
        "last_updated": None,
    }


def save_progress(progress):
    """Save current progress to checkpoint file."""
    progress["last_updated"] = datetime.now().isoformat()
    try:
        with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
            json.dump(progress, f, indent=2, ensure_ascii=False)
    except IOError as e:
        logging.error(f"Progress kaydedilemedi: {e}")


def clear_progress():
    """Remove progress file to start fresh."""
    if os.path.exists(PROGRESS_FILE):
        os.remove(PROGRESS_FILE)
        logging.info("Progress dosyası silindi, sıfırdan başlanacak.")
