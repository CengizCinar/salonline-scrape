"""
Cookie Manager: loads cookies, creates authenticated sessions, validates login state.

Supports multiple cookie input formats:
1. JSON array: [{"name": "x", "value": "y", "domain": ".salonline.com"}, ...]
2. Cookie string: "key1=val1; key2=val2; ..."
3. Netscape cookie.txt format
"""

import json
import logging
import os
import random
import re

import requests

from config.settings import (
    BASE_URL,
    COOKIES_FILE,
    USER_AGENTS,
    REQUEST_TIMEOUT,
)

logger = logging.getLogger(__name__)


def load_cookies(cookie_source=None):
    """
    Load cookies from file or string.
    
    Args:
        cookie_source: Path to cookie file, cookie string, or None (uses default path).
    
    Returns:
        dict: {cookie_name: cookie_value, ...}
    """
    if cookie_source is None:
        cookie_source = COOKIES_FILE
    
    # If it's a file path, read its content
    if os.path.isfile(cookie_source):
        logger.info(f"Cookie dosyası okunuyor: {cookie_source}")
        with open(cookie_source, "r", encoding="utf-8") as f:
            content = f.read().strip()
    else:
        content = cookie_source.strip()
    
    # Try JSON format first
    try:
        data = json.loads(content)
        return _parse_json_cookies(data)
    except (json.JSONDecodeError, TypeError):
        pass
    
    # Try cookie string format (key=val; key2=val2)
    if "=" in content and "\t" not in content:
        return _parse_cookie_string(content)
    
    # Try Netscape format
    if content.startswith("#") or "\t" in content:
        return _parse_netscape_cookies(content)
    
    logger.error("Cookie formatı tanınamadı. JSON, cookie string veya Netscape formatı kullanın.")
    return {}


def _parse_json_cookies(data):
    """Parse JSON cookie array format."""
    cookies = {}
    
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                # Skip instruction/comment entries
                if "_comment" in item or "_instructions" in item:
                    continue
                
                name = item.get("name")
                value = item.get("value")
                if name and value is not None:
                    cookies[name] = str(value)
    elif isinstance(data, dict):
        # Simple {key: value} format
        for name, value in data.items():
            if not name.startswith("_"):
                cookies[name] = str(value)
    
    logger.info(f"JSON'dan {len(cookies)} cookie yüklendi")
    return cookies


def _parse_cookie_string(content):
    """Parse 'key=val; key2=val2' format."""
    cookies = {}
    # Handle both semicolon-separated and newline-separated
    for line in content.replace("\n", ";").split(";"):
        line = line.strip()
        if "=" in line:
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if key:
                cookies[key] = value
    
    logger.info(f"Cookie string'den {len(cookies)} cookie yüklendi")
    return cookies


def _parse_netscape_cookies(content):
    """Parse Netscape/Mozilla cookie.txt format."""
    cookies = {}
    for line in content.split("\n"):
        line = line.strip()
        if line.startswith("#") or not line:
            continue
        parts = line.split("\t")
        if len(parts) >= 7:
            domain = parts[0]
            if "salonline" in domain:
                name = parts[5]
                value = parts[6]
                cookies[name] = value
    
    logger.info(f"Netscape formatından {len(cookies)} cookie yüklendi")
    return cookies


from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

def create_session(cookies=None):
    """
    Create a requests.Session with cookies and realistic headers.
    
    Args:
        cookies: dict of {name: value} cookies, or None to load from file.
    
    Returns:
        requests.Session configured with auth cookies and headers.
    """
    if cookies is None:
        cookies = load_cookies()
    
    session = requests.Session()
    
    # Bağlantı havuzunu genişlet (Optimization Report 2.5)
    adapter = HTTPAdapter(
        pool_connections=50,   # eşzamanlı host bağlantısı
        pool_maxsize=50,       # pool başına max bağlantı
        max_retries=Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504]
        )
    )
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    
    # Set cookies for both domain variants to ensure they're sent
    for name, value in cookies.items():
        session.cookies.set(name, value, domain=".salonline.com")
        session.cookies.set(name, value, domain="www.salonline.com")
    
    # Set realistic headers
    user_agent = random.choice(USER_AGENTS)
    session.headers.update({
        "User-Agent": user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,nl;q=0.8",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
        "Referer": "https://www.salonline.com/en/brands",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-User": "?1",
        "Cache-Control": "max-age=0",
    })
    
    logger.info(f"Session oluşturuldu ({len(cookies)} cookie, UA: {user_agent[:50]}...)")
    return session


def validate_session(session):
    """
    Validate that the session can see prices (i.e., user is logged in).
    
    Returns:
        tuple: (is_valid: bool, message: str)
    """
    test_url = f"{BASE_URL}/brands/18-21-man-made"
    
    try:
        logger.info(f"Cookie doğrulanıyor: {test_url}")
        response = session.get(test_url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        
        html = response.text
        
        # Check for signs of being logged in
        # If "Log in for prices" or "Log in to see prices" appears → NOT logged in
        login_indicators = [
            "Log in for prices",
            "Log in to see prices",
            "Inloggen voor prijzen",
            "login-for-prices",
        ]
        
        for indicator in login_indicators:
            if indicator.lower() in html.lower():
                logger.warning(f"Fiyatlar görünmüyor - '{indicator}' bulundu")
                return False, (
                    "Cookie'ler geçersiz veya süresi dolmuş. "
                    "Fiyatlar görünmüyor. Lütfen cookie'lerinizi güncelleyin."
                )
        
        # Check for price indicators (€, price class, etc.)
        price_patterns = [
            r'€\s*\d+',
            r'price["\s]',
            r'data-price',
            r'product-price',
        ]
        
        has_price = any(
            re.search(pattern, html, re.IGNORECASE) 
            for pattern in price_patterns
        )
        
        if has_price:
            logger.info("✅ Cookie'ler geçerli - fiyatlar görünüyor!")
            return True, "Cookie'ler geçerli, fiyatlar görünüyor."
        
        # Uncertain - could still be valid but no products with prices on this page
        logger.warning("Fiyat göstergesi bulunamadı, ancak login sorunu da yok. Devam ediliyor.")
        return True, "Cookie'ler muhtemelen geçerli (fiyat göstergesi bulunamadı ama login sorunu yok)."
    
    except requests.RequestException as e:
        logger.error(f"Cookie doğrulama hatası: {e}")
        return False, f"Bağlantı hatası: {e}"


def get_authenticated_session(cookie_source=None):
    """
    Convenience function: load cookies, create session, validate.
    
    Returns:
        tuple: (session, is_valid, message)
    """
    cookies = load_cookies(cookie_source)
    
    if not cookies:
        return None, False, (
            "Hiç cookie bulunamadı. Lütfen config/cookies.json dosyasını doldurun."
        )
    
    session = create_session(cookies)
    is_valid, message = validate_session(session)
    
    return session, is_valid, message
