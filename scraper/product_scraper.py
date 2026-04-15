"""
Product Scraper: extracts detailed product information from individual product pages.
"""

import logging
import re

from bs4 import BeautifulSoup

from config.settings import REQUEST_TIMEOUT
from scraper.utils import retry_on_failure, smart_delay

logger = logging.getLogger(__name__)


@retry_on_failure()
def fetch_product_page(session, url):
    """Fetch a single product detail page."""
    response = session.get(url, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response.text


def extract_price(soup):
    """
    Extract price information from the product page.
    
    Returns:
        tuple: (current_price, original_price, currency)
    """
    current_price = None
    original_price = None
    currency = "EUR"
    
    # Strategy 1: Look for price-related elements with common CSS classes
    price_selectors = [
        # Common e-commerce price class patterns
        '[class*="price"]',
        '[class*="Price"]',
        '[data-price]',
        '[itemprop="price"]',
        '[class*="amount"]',
    ]
    
    for selector in price_selectors:
        elements = soup.select(selector)
        for elem in elements:
            text = elem.get_text(strip=True)
            
            # Look for price patterns like €12.95, € 12,95, 12.95€
            price_match = re.search(
                r'[€$£]\s*([\d.,]+)|'   # €12.95 or € 12,95
                r'([\d.,]+)\s*[€$£]|'   # 12.95€
                r'EUR\s*([\d.,]+)',       # EUR 12.95
                text
            )
            
            if price_match:
                raw_price = next(g for g in price_match.groups() if g)
                parsed = _parse_price_value(raw_price)
                
                if parsed is not None:
                    # Check if this is a strike-through (original) price
                    is_original = (
                        elem.find_parent(class_=re.compile(r"old|original|was|from|strike|crossed", re.I))
                        or elem.name == "s"
                        or elem.name == "del"
                        or "line-through" in elem.get("style", "")
                        or any("old" in c or "original" in c or "was" in c or "from" in c 
                               for c in elem.get("class", []))
                    )
                    
                    if is_original:
                        if original_price is None:
                            original_price = parsed
                    else:
                        if current_price is None:
                            current_price = parsed
            
            # Check for data-price attribute
            data_price = elem.get("data-price")
            if data_price:
                parsed = _parse_price_value(data_price)
                if parsed is not None and current_price is None:
                    current_price = parsed
    
    # Strategy 2: Search the entire page text for price patterns
    if current_price is None:
        page_text = soup.get_text()
        price_matches = re.findall(r'€\s*([\d]+[.,]\d{2})', page_text)
        if price_matches:
            prices = [_parse_price_value(p) for p in price_matches]
            prices = [p for p in prices if p is not None and p > 0]
            if prices:
                current_price = min(prices)  # Take the lowest (likely the sale price)
                if len(prices) > 1:
                    original_price = max(prices)  # Highest is likely original
    
    # Detect currency
    page_text = soup.get_text()
    if "€" in page_text:
        currency = "EUR"
    elif "$" in page_text:
        currency = "USD"
    elif "£" in page_text:
        currency = "GBP"
    
    return current_price, original_price, currency


def _parse_price_value(raw):
    """Parse a price string like '12,95' or '12.95' into a float."""
    try:
        raw = raw.strip()
        # Handle European format: 1.234,56 → 1234.56
        if "," in raw and "." in raw:
            if raw.rindex(",") > raw.rindex("."):
                raw = raw.replace(".", "").replace(",", ".")
            else:
                raw = raw.replace(",", "")
        elif "," in raw:
            raw = raw.replace(",", ".")
        
        return round(float(raw), 2)
    except (ValueError, TypeError):
        return None


def extract_breadcrumbs(soup):
    """Extract category info from breadcrumbs."""
    breadcrumbs = []
    
    # Common breadcrumb patterns
    bc_container = (
        soup.find(class_=re.compile(r"breadcrumb", re.I))
        or soup.find("nav", attrs={"aria-label": re.compile(r"breadcrumb", re.I)})
        or soup.find("ol", class_=re.compile(r"breadcrumb", re.I))
    )
    
    if bc_container:
        for link in bc_container.find_all("a"):
            text = link.get_text(strip=True)
            if text and text.lower() not in ("home", "huis"):
                breadcrumbs.append(text)
    
    return breadcrumbs


def extract_product_data(html, product_url, brand_name=None):
    """
    Extract all product data from a product detail page.
    
    Args:
        html: page HTML content
        product_url: URL of the product page
        brand_name: brand name (from collector)
    
    Returns:
        dict with product data fields
    """
    soup = BeautifulSoup(html, "lxml")
    
    data = {
        "brand_name": brand_name or "",
        "product_name": "",
        "product_url": product_url,
        "price": None,
        "original_price": None,
        "currency": "EUR",
        "volume_size": "",
        "ean": "",
        "category": "",
        "subcategory": "",
        "in_stock": "",
        "rating": "",
        "review_count": "",
        "description": "",
        "image_url": "",
    }
    
    # ── Product Name ──
    # User requested to use the actual h1 tag which contains the clean product name
    h1 = soup.find("h1")
    if h1:
        # The h1 often contains a span with the brand name. We can just get all text
        # or remove the span text. Getting all text usually gives "Brand Product Name"
        # Since they want clean product name, let's extract the text and clean it
        name_text = h1.get_text(separator=" ", strip=True)
        # Remove any quotes or extra whitespace
        name_text = name_text.replace('\"', '').strip()
        data["product_name"] = name_text
    else:
        og_title = soup.find("meta", property="og:title")
        if og_title and og_title.get("content"):
            title = og_title["content"]
            title = re.sub(r'(?i)^(want to buy|koop|buy)\s+', '', title)
            title = title.split('?')[0].replace(" | Salonline.com", "").strip()
            data["product_name"] = title
        else:
            title_tag = soup.find("title")
            if title_tag:
                data["product_name"] = title_tag.get_text(strip=True).replace(" | Salonline.com", "").strip()
    
    # ── Brand Name (from page if not provided) ──
    if not data["brand_name"]:
        breadcrumbs = extract_breadcrumbs(soup)
        if len(breadcrumbs) >= 2:
            # Typically: Home > Brands > BrandName > Category > Product
            for bc in breadcrumbs:
                if "brand" not in bc.lower():
                    data["brand_name"] = bc
                    break
    
    # ── Prices ──
    current_price, original_price, currency = extract_price(soup)
    data["price"] = current_price
    data["original_price"] = original_price
    data["currency"] = currency
    
    # ── Volume / Size ──
    # Often in the product name or in a dedicated field
    volume_match = re.search(
        r'(\d+(?:[.,]\d+)?\s*(?:ml|l|g|gr|kg|oz|fl\.?\s*oz|pieces?|stuks?|pcs?))',
        data["product_name"],
        re.IGNORECASE,
    )
    if volume_match:
        data["volume_size"] = volume_match.group(1).strip()
    else:
        # Try to find in page content
        for elem in soup.find_all(class_=re.compile(r"variant|size|volume|inhoud", re.I)):
            text = elem.get_text(strip=True)
            vol_match = re.search(r'(\d+(?:[.,]\d+)?\s*(?:ml|l|g|gr|kg|oz))', text, re.I)
            if vol_match:
                data["volume_size"] = vol_match.group(1).strip()
                break
    
    # ── EAN / Barcode ──
    # Look for EAN in product specifications
    page_text = soup.get_text()
    ean_match = re.search(r'(?:EAN|Barcode|GTIN)[:\s]*(\d{8,13})', page_text, re.I)
    if ean_match:
        data["ean"] = ean_match.group(1)
    else:
        # Try meta tags
        for meta in soup.find_all("meta"):
            if meta.get("property") in ("product:ean", "og:product:ean"):
                data["ean"] = meta.get("content", "")
                break
    
    # ── Category & Subcategory ──
    breadcrumbs = extract_breadcrumbs(soup)
    # Typical breadcrumb: Home > Brands > BrandName | Home > Category > Subcategory > Product
    # Filter out "Home", "Brands", brand name from breadcrumbs
    categories = [
        bc for bc in breadcrumbs 
        if bc.lower() not in ("home", "huis", "brands", "merken", data["brand_name"].lower())
        and not bc.lower().startswith("brand")
    ]
    if categories:
        data["category"] = categories[0] if len(categories) > 0 else ""
        data["subcategory"] = categories[1] if len(categories) > 1 else ""
    
    # ── Stock Status ──
    # User specifically pointed out: <span class="text-s-green-500 mr-1 whitespace-nowrap">Stock: 5 (9)</span>
    stock_span = soup.find("span", text=re.compile(r"Stock:\s*(\d+)", re.I))
    if not stock_span:
        stock_span = soup.find(lambda tag: tag.name == "span" and "text-s-green-500" in tag.get("class", []) and "Stock" in tag.get_text())

    if stock_span:
        stock_text = stock_span.get_text(strip=True)
        # Extract just the first numeric quantity if needed, otherwise leave the text (e.g. 'Stock: 5 (9)')
        # They asked for "su elementte yazan degerler" so we can provide the full text cleaned:
        data["in_stock"] = stock_text.replace("Stock:", "").strip()
    else:
        # Fallback to general indicators
        stock_indicators = {
            "in stock": "In Stock",
            "op voorraad": "In Stock",
            "in voorraad": "In Stock",
            "available": "In Stock",
            "beschikbaar": "In Stock",
            "out of stock": "Out of Stock",
            "niet op voorraad": "Out of Stock",
            "uitverkocht": "Out of Stock",
            "sold out": "Out of Stock",
            "temporarily out of stock": "Out of Stock",
        }
        
        page_lower = page_text.lower()
        for indicator, status in stock_indicators.items():
            if indicator in page_lower:
                data["in_stock"] = status
                break
        
        if not data["in_stock"]:
            # Check for add-to-cart button as a hint
            add_to_cart = soup.find(["button", "a"], text=re.compile(r"add to cart|in winkelwagen|bestellen", re.I))
            if add_to_cart:
                data["in_stock"] = "In Stock"
    
    # ── Rating & Reviews ──
    # Look for rating in various formats
    rating_elem = soup.find(attrs={"itemprop": "ratingValue"})
    if rating_elem:
        data["rating"] = rating_elem.get("content", rating_elem.get_text(strip=True))
    else:
        rating_match = re.search(r'(\d(?:[.,]\d)?)\s*/\s*5', page_text)
        if rating_match:
            data["rating"] = rating_match.group(1).replace(",", ".")
    
    review_elem = soup.find(attrs={"itemprop": "reviewCount"})
    if review_elem:
        data["review_count"] = review_elem.get("content", review_elem.get_text(strip=True))
    else:
        review_match = re.search(r'(?:reviews?|beoordelingen?)\s*\((\d+)\)', page_text, re.I)
        if review_match:
            data["review_count"] = review_match.group(1)
    
    # ── Description ──
    desc_elem = soup.find(attrs={"itemprop": "description"})
    if desc_elem:
        data["description"] = desc_elem.get_text(strip=True)[:500]  # Limit length
    else:
        og_desc = soup.find("meta", property="og:description")
        if og_desc and og_desc.get("content"):
            desc = og_desc["content"]
            # Clean up the salonline boilerplate
            desc = re.sub(r'✔.*?✔', '', desc).strip()
            data["description"] = desc[:500]
    
    
    return data


def scrape_product(session, product_url, brand_name=None):
    """
    Main entry point: fetch and parse a single product page.
    
    Args:
        session: authenticated requests.Session
        product_url: URL of the product detail page
        brand_name: brand name for the data record
    
    Returns:
        dict with product data, or None if failed
    """
    data = None
    try:
        html = fetch_product_page(session, product_url)
        data = extract_product_data(html, product_url, brand_name)
        
        logger.debug(
            f"  ✓ {data['product_name'][:50]} │ "
            f"{'€' + str(data['price']) if data['price'] else 'fiyat yok'}"
        )
    except Exception as e:
        logger.error(f"  ✗ Ürün scrape hatası ({product_url}): {e}")
    finally:
        smart_delay()
        
    return data
