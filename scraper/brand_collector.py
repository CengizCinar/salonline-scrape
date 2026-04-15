"""
Brand Collector: scrapes all brand names and URLs from the brands page.

The brands page uses Alpine.js x-data attributes with embedded JSON
containing brand data grouped by first letter (A-Z).
"""

import html as html_module
import json
import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from config.settings import BASE_URL, BRANDS_URL, REQUEST_TIMEOUT
from scraper.utils import retry_on_failure, smart_delay

logger = logging.getLogger(__name__)


@retry_on_failure()
def fetch_brands_page(session):
    """Fetch the main brands page HTML."""
    logger.info(f"Marka listesi sayfası alınıyor: {BRANDS_URL}")
    response = session.get(BRANDS_URL, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response.text


def parse_brand_links(page_html):
    """
    Extract unique brand data from the brands page.
    
    Brands are embedded in Alpine.js x-data attributes as JSON arrays,
    grouped alphabetically (one x-data per letter block).
    
    Returns:
        list of dict: [{"name": "Brand Name", "url": "https://...", "slug": "brand-slug"}, ...]
    """
    soup = BeautifulSoup(page_html, "lxml")
    
    brands = {}
    
    # Strategy 1: Extract from x-data attributes containing brand JSON
    for elem in soup.find_all(attrs={"x-data": True}):
        xdata = elem.get("x-data", "")
        if "brands:" not in xdata or "JSON.parse" not in xdata:
            continue
        
        # Extract the JSON string from: { brands: JSON.parse('...') ...}
        json_match = re.search(r"JSON\.parse\('(.+?)'\)", xdata, re.DOTALL)
        if not json_match:
            continue
        
        raw_json = json_match.group(1)
        
        # Unescape unicode sequences like \u0022 → "
        try:
            decoded = raw_json.encode("utf-8").decode("unicode_escape")
        except (UnicodeDecodeError, UnicodeEncodeError):
            # Fallback: manual replacement
            decoded = raw_json.replace("\\u0022", '"').replace("\\u0027", "'").replace("\\u0026", "&")
        
        try:
            brand_list = json.loads(decoded)
        except json.JSONDecodeError:
            logger.warning(f"JSON parse hatası bir x-data bloğunda, atlanıyor")
            continue
        
        if not isinstance(brand_list, list):
            continue
        
        for brand_data in brand_list:
            if not isinstance(brand_data, dict):
                continue
            
            name = brand_data.get("Name", "")
            slug = brand_data.get("NameURI", "")
            brand_id = brand_data.get("ID", "")
            
            if name and slug and slug not in brands:
                brands[slug] = {
                    "name": name,
                    "url": f"{BASE_URL}/brands/{slug}",
                    "slug": slug,
                    "id": brand_id,
                }
    
    # Strategy 2: Fallback — scan for /en/brands/slug links in HTML
    if not brands:
        logger.warning("x-data'dan marka bulunamadı, link taramasına geçiliyor...")
        brand_pattern = re.compile(r"/en/brands/([a-z0-9][a-z0-9-]+[a-z0-9])")
        
        for match in brand_pattern.finditer(page_html):
            slug = match.group(1)
            if slug not in brands:
                brands[slug] = {
                    "name": slug.replace("-", " ").title(),
                    "url": f"{BASE_URL}/brands/{slug}",
                    "slug": slug,
                    "id": None,
                }
    
    brand_list = sorted(brands.values(), key=lambda b: b["name"].lower())
    logger.info(f"Toplam {len(brand_list)} marka bulundu")
    return brand_list


def collect_all_brands(session):
    """
    Main entry point: fetch brands page and extract all brand links.
    
    Args:
        session: authenticated requests.Session
    
    Returns:
        list of dict: [{"name": "...", "url": "...", "slug": "..."}, ...]
    """
    html = fetch_brands_page(session)
    brands = parse_brand_links(html)
    
    if not brands:
        logger.error("Hiç marka bulunamadı! Site yapısı değişmiş olabilir.")
    else:
        # Log first and last few brands for verification
        logger.info("İlk 5 marka:")
        for b in brands[:5]:
            logger.info(f"  → {b['name']} ({b['slug']})")
        if len(brands) > 10:
            logger.info(f"  ... ({len(brands) - 10} marka daha)")
            logger.info("Son 5 marka:")
            for b in brands[-5:]:
                logger.info(f"  → {b['name']} ({b['slug']})")
    
    return brands
