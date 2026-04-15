"""
Product Collector: for a given brand, collects all product URLs across all pages.
Handles pagination (?page=1, ?page=2, etc.)
"""

import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from config.settings import BASE_URL, REQUEST_TIMEOUT
from scraper.utils import retry_on_failure, smart_delay

logger = logging.getLogger(__name__)


@retry_on_failure()
def fetch_brand_page(session, url):
    """Fetch a single brand page (may be paginated)."""
    response = session.get(url, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response.text


def parse_product_links(html):
    """
    Extract product URLs from a brand page.
    
    Product URLs follow the pattern: /en/product/{product-slug}
    
    Returns:
        list of str: product URLs
    """
    soup = BeautifulSoup(html, "lxml")
    
    product_urls = set()
    product_pattern = re.compile(r"/en/product/[a-z0-9-]+")
    
    for link in soup.find_all("a", href=True):
        href = link["href"]
        if product_pattern.search(href):
            # Make absolute URL
            if href.startswith("/"):
                href = urljoin("https://www.salonline.com", href)
            product_urls.add(href)
    
    return list(product_urls)


def has_next_page(html, current_page):
    """
    Check if there's a next page of products.
    
    Looks for pagination links that point to page=current_page+1,
    or for a "next" button/link.
    """
    soup = BeautifulSoup(html, "lxml")
    
    next_page = current_page + 1
    
    # Method 1: Look for a link with ?page=N+1
    for link in soup.find_all("a", href=True):
        href = link["href"]
        if f"page={next_page}" in href:
            return True
            
    # Method 4: Livewire buttons
    livewire_next = soup.find_all("button", attrs={"wire:click": lambda v: v and "nextPage" in str(v)})
    for btn in livewire_next:
        if "disabled" not in btn.attrs and "disabled" not in btn.get("wire:loading.attr", ""):
            return True
            
    # Method 2: Look for pagination elements with "next" or ">" or "»"
    pagination = soup.find_all(["a", "button", "li"], class_=re.compile(r"next|pagination|page", re.I))
    for elem in pagination:
        text = elem.get_text(strip=True).lower()
        if text in (">", "»", "next", "volgende", "→", "next »"):
            if "disabled" not in elem.attrs and "disabled" not in elem.get("class", []):
                return True
    
    # Method 3: Check if we found any products on this page
    # If we found 24 products on the current page, there is likely a next page.
    # Salonline uses 24 products per page.
    products = parse_product_links(html)
    if len(products) >= 24:
        return True
        
    return False


def collect_brand_products(session, brand_url, brand_name=None):
    """
    Collect ALL product URLs for a given brand, handling pagination.
    
    Args:
        session: authenticated requests.Session
        brand_url: URL of the brand page (e.g., .../brands/wella-professionals)
        brand_name: brand name for logging
    
    Returns:
        list of str: all product URLs for this brand
    """
    if brand_name:
        logger.info(f"📦 Marka ürünleri toplanıyor: {brand_name}")
    
    all_product_urls = []
    page = 1
    seen_urls = set()
    consecutive_empty = 0
    
    while True:
        # Build paginated URL
        if page == 1:
            page_url = brand_url
        else:
            separator = "&" if "?" in brand_url else "?"
            page_url = f"{brand_url}{separator}page={page}"
        
        logger.debug(f"  Sayfa {page}: {page_url}")
        
        try:
            html = fetch_brand_page(session, page_url)
        except Exception as e:
            logger.error(f"  Sayfa {page} alınamadı: {e}")
            break
        
        # Extract product URLs from this page
        page_products = parse_product_links(html)
        
        # Filter out already seen URLs (dedup across pages)
        new_products = [url for url in page_products if url not in seen_urls]
        
        if not new_products:
            consecutive_empty += 1
            if consecutive_empty >= 2 or page > 1:
                # No new products found, we've reached the end
                logger.debug(f"  Sayfa {page}: yeni ürün yok, pagination sonu")
                break
        else:
            consecutive_empty = 0
            seen_urls.update(new_products)
            all_product_urls.extend(new_products)
            logger.info(f"  Sayfa {page}: {len(new_products)} ürün bulundu (toplam: {len(all_product_urls)})")
        
        # Check if there's a next page
        if not has_next_page(html, page):
            logger.debug(f"  Sonraki sayfa yok, pagination sonu")
            break
        
        page += 1
        smart_delay()  # Be polite between page requests
    
    logger.info(f"  ✅ {brand_name or 'Marka'}: toplam {len(all_product_urls)} ürün")
    return all_product_urls
