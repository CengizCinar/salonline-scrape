#!/usr/bin/env python3
"""
Salonline.com Product Scraper
==============================
Tüm markaların ürün bilgilerini (indirimli fiyatlar dahil) scrape eder
ve CSV/Excel formatında kaydeder.

Kullanım:
    python main.py                          # Tüm markalar
    python main.py --brand wella            # Belirli marka (isim içinde ara)
    python main.py --resume                 # Kaldığı yerden devam
    python main.py --output csv             # Sadece CSV
    python main.py --delay 2.0              # İstekler arası 2 saniye
    python main.py --test                   # Test modu (ilk marka, max 5 ürün)
    python main.py --validate-cookies       # Sadece cookie doğrulama
"""

import argparse
import json
import logging
import os
import sys
import threading
import csv
from datetime import datetime

_thread_local = threading.local()

def get_thread_session(cookies_dict):
    if not hasattr(_thread_local, 'session'):
        from scraper.cookie_manager import create_session
        _thread_local.session = create_session(cookies_dict)
    return _thread_local.session

def _scrape_product_worker(cookies_dict, product_url, brand_name):
    """Worker wrapper to ensure thread-safe sessions."""
    from scraper.product_scraper import scrape_product
    session = get_thread_session(cookies_dict)
    return scrape_product(session, product_url, brand_name)

import pandas as pd
from tqdm import tqdm

from config.settings import OUTPUT_DIR, REQUEST_DELAY, PROGRESS_FILE
from scraper.cookie_manager import get_authenticated_session
from scraper.brand_collector import collect_all_brands
from scraper.product_collector import collect_brand_products
from scraper.product_scraper import scrape_product
from scraper.utils import (
    setup_logging,
    smart_delay,
    load_progress,
    save_progress,
    clear_progress,
)

logger = logging.getLogger(__name__)


def parse_args():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Salonline.com ürün scraper - tüm marka ve ürün bilgilerini toplar.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    
    parser.add_argument(
        "--brand",
        type=str,
        default=None,
        help="Belirli bir marka ismi (kısmi eşleşme). Örn: --brand wella",
    )
    parser.add_argument(
        "--output",
        choices=["csv", "xlsx", "both"],
        default="both",
        help="Çıktı formatı (default: both)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=None,
        help=f"İstekler arası bekleme süresi, saniye (default: {REQUEST_DELAY})",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Kaldığı yerden devam et (progress.json kullanarak)",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Progress'i sıfırla, baştan başla",
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Test modu: sadece ilk markadan max 5 ürün",
    )
    parser.add_argument(
        "--validate-cookies",
        action="store_true",
        help="Sadece cookie'leri doğrula, scrape yapma",
    )
    parser.add_argument(
        "--cookies",
        type=str,
        default=None,
        help="Cookie dosyası yolu veya cookie string'i",
    )
    
    return parser.parse_args()



def run_scraper(args):
    """Main scraper orchestration."""
    
    # ── Step 1: Authenticate ──
    logger.info("=" * 60)
    logger.info("🔐 Cookie'ler yükleniyor ve doğrulanıyor...")
    logger.info("=" * 60)
    
    session, is_valid, message = get_authenticated_session(args.cookies)
    
    if not session:
        logger.error(f"❌ {message}")
        logger.error("Lütfen config/cookies.json dosyasını cookie'lerinizle doldurun.")
        sys.exit(1)
    
    logger.info(f"{'✅' if is_valid else '⚠️'} {message}")
    
    if args.validate_cookies:
        return  # Only validate, don't scrape
    
    if not is_valid:
        logger.error("Cookie'ler geçersiz. --validate-cookies ile tekrar deneyin.")
        response = input("Yine de devam etmek istiyor musunuz? (e/h): ").strip().lower()
        if response != "e":
            sys.exit(1)
    
    # ── Step 2: Set delay ──
    if args.delay:
        import config.settings as settings
        settings.REQUEST_DELAY = args.delay
        logger.info(f"⏱️ İstek gecikmesi: {args.delay}s")
    
    # ── Step 3: Load progress if resuming ──
    progress = load_progress() if args.resume else {
        "completed_brands": [],
        "current_brand": None,
        "completed_products": [],
        "last_updated": None,
    }
    
    if args.fresh:
        clear_progress()
        progress = {
            "completed_brands": [],
            "current_brand": None,
            "completed_products": [],
            "last_updated": None,
        }
    
    if args.resume and progress.get("completed_brands"):
        logger.info(f"🔄 Devam ediliyor - {len(progress['completed_brands'])} marka tamamlanmış")
    
    # ── Step 4: Collect brands ──
    logger.info("")
    logger.info("=" * 60)
    logger.info("📋 Marka listesi toplanıyor...")
    logger.info("=" * 60)
    
    all_brands = collect_all_brands(session)
    
    if not all_brands:
        logger.error("Hiç marka bulunamadı! İşlem durduruluyor.")
        sys.exit(1)
    
    # Filter to specific brand if requested
    if args.brand:
        search = args.brand.lower()
        filtered = [b for b in all_brands if search in b["name"].lower() or search in b["slug"]]
        if not filtered:
            logger.error(f"'{args.brand}' ile eşleşen marka bulunamadı.")
            logger.info("Mevcut markalar:")
            for b in all_brands[:20]:
                logger.info(f"  - {b['name']} ({b['slug']})")
            sys.exit(1)
        all_brands = filtered
        logger.info(f"🔍 Filtrelendi: {len(all_brands)} marka eşleşti")
    
    # Test mode: only first brand
    if args.test:
        all_brands = all_brands[:1]
        logger.info(f"🧪 Test modu: sadece '{all_brands[0]['name']}'")
    
    # Skip already completed brands (resume)
    completed_slugs = set(progress.get("completed_brands", []))
    remaining_brands = [b for b in all_brands if b["slug"] not in completed_slugs]
    
    if len(remaining_brands) < len(all_brands):
        logger.info(f"⏭️ {len(all_brands) - len(remaining_brands)} marka atlanıyor (zaten tamamlanmış)")
    
    # ── Step 5: Load existing data if resuming ──
    all_products_count = 0
    main_csv_file = os.path.join(OUTPUT_DIR, f"salonline_products_{datetime.now().strftime('%Y-%m-%d_%H-%M')}.csv")
    
    # ── Step 5: Initialize CSV ──
    # If resuming, we don't need to write headers.
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    if args.resume and os.path.exists(main_csv_file):
        try:
            existing_df = pd.read_csv(main_csv_file)
            all_products_count = len(existing_df)
            logger.info(f"📂 Mevcut CSV bulundu. {all_products_count} ürün yüklendi/atlanıldı")
        except Exception as e:
            logger.warning(f"Mevcut veri okunamadı: {e}")
    
    # ── Step 6: Main scraping loop ──
    logger.info("")
    logger.info("=" * 60)
    logger.info(f"🚀 Scraping başlıyor: {len(remaining_brands)} marka")
    logger.info("=" * 60)
    
    from concurrent.futures import ThreadPoolExecutor, as_completed
    
    brand_pbar = tqdm(remaining_brands, desc="Markalar", unit="marka", position=0)
    
    with ThreadPoolExecutor(max_workers=10) as executor:
        for brand in brand_pbar:
            brand_name = brand["name"]
            brand_url = brand["url"]
            brand_slug = brand["slug"]
            
            brand_pbar.set_description(f"📦 {brand_name[:30]}")
            
            progress["current_brand"] = brand_slug
            save_progress(progress)
            
            # Collect product URLs for this brand
            try:
                product_urls = collect_brand_products(session, brand_url, brand_name)
            except Exception as e:
                logger.error(f"❌ Marka ürünleri toplanamadı ({brand_name}): {e}")
                continue
            
            if not product_urls:
                logger.warning(f"⚠️ {brand_name}: hiç ürün bulunamadı, atlanıyor")
                progress["completed_brands"].append(brand_slug)
                save_progress(progress)
                continue
            
            # Test mode: limit products
            if args.test:
                product_urls = product_urls[:5]
                logger.info(f"🧪 Test modu: {len(product_urls)} ürüne sınırlandı")
            
            # Skip already scraped products (resume)
            completed_product_urls = set(progress.get("completed_products", []))
            remaining_products = [u for u in product_urls if u not in completed_product_urls]
            
            if len(remaining_products) < len(product_urls):
                logger.info(f"⏭️ {len(product_urls) - len(remaining_products)} ürün atlanıyor (zaten scraped)")
            
            # Scrape each product in parallel
            completed_count = 0
            cookies_dict = session.cookies.get_dict() # Capture cookies for workers
            product_pbar = tqdm(
                total=len(remaining_products),
                desc=f"  {brand_name[:25]}",
                unit="ürün",
                position=1,
                leave=False,
            )
            
            future_to_url = {
                executor.submit(_scrape_product_worker, cookies_dict, url, brand_name): url 
                for url in remaining_products
            }
            for future in as_completed(future_to_url):
                url = future_to_url[future]
                try:
                    product_data = future.result()
                    if product_data:
                        _append_single_to_csv(product_data, main_csv_file)
                        all_products_count += 1
                        progress["completed_products"].append(url)
                except Exception as exc:
                    logger.error(f"Ürün hatası ({url}): {exc}")
                finally:
                    product_pbar.update(1)
                    completed_count += 1
                    if completed_count % 50 == 0:
                        save_progress(progress)
        
        product_pbar.close()
        
        # Mark brand as completed
        progress["completed_brands"].append(brand_slug)
        progress["completed_products"] = []  # Reset per-brand to save memory
        save_progress(progress)
        
        logger.info(f"✅ {brand_name}: tamamlandı ({len(product_urls)} ürün)")
        smart_delay()  # Extra delay between brands

    brand_pbar.close()
    
    # ── Step 7: Export final results (Convert to Excel if needed) ──
    logger.info("")
    logger.info("=" * 60)
    logger.info(f"💾 Tüm işlemler bitti. Toplam {all_products_count} ürün CSV'ye aktarıldı.")
    logger.info("=" * 60)
    
    if os.path.exists(main_csv_file) and args.output in ("xlsx", "both"):
        try:
            logger.info("Excel dönüşümü yapılıyor...")
            df = pd.read_csv(main_csv_file)
            xlsx_path = main_csv_file.replace(".csv", ".xlsx")
            with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Ürünler")
            logger.info(f"📊 Excel kaydedildi: {xlsx_path}")
        except Exception as e:
            logger.error(f"Excel'e çevrilirken hata: {e}")
    
    # Clean up progress
    if os.path.exists(PROGRESS_FILE):
        os.remove(PROGRESS_FILE)
    
    # ── Summary ──
    logger.info("")
    logger.info("=" * 60)
    logger.info("📊 ÖZET")
    logger.info("=" * 60)
    logger.info(f"  Toplam marka: {len(all_brands)}")
    logger.info(f"  Toplam ürün (CSV): {all_products_count}")
    logger.info(f"  Dosya: {main_csv_file}")
    logger.info("=" * 60)


def _append_single_to_csv(product, csv_path):
    """Append a single product directly to the main CSV file using streaming DictWriter."""
    if not product:
        return
        
    file_exists = os.path.exists(csv_path)
    
    # Map to Turkish headers
    mapped_product = {
        "Marka": product.get("brand_name", ""),
        "Urun Adi": product.get("product_name", ""),
        "Boyut": product.get("volume_size", ""),
        "Stok Adedi": product.get("in_stock", ""),
        "Ean": product.get("ean", ""),
        "Fiyat": product.get("price", "")
    }
    
    fieldnames = ["Marka", "Urun Adi", "Boyut", "Stok Adedi", "Ean", "Fiyat"]
    
    try:
        with open(csv_path, 'a', newline='', encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            if not file_exists:
                writer.writeheader()
            writer.writerow(mapped_product)
    except Exception as e:
        logger.warning(f"CSV'ye ekleme yapılamadı: {e}")


def main():
    """Entry point."""
    args = parse_args()
    setup_logging()
    
    logger.info("🚀 Salonline.com Scraper v1.0")
    logger.info(f"⏰ Başlangıç: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    try:
        run_scraper(args)
    except KeyboardInterrupt:
        logger.info("\n⚠️ Kullanıcı tarafından durduruldu. Progress kaydedildi.")
        logger.info("Kaldığı yerden devam etmek için: python main.py --resume")
    except Exception as e:
        logger.exception(f"💥 Beklenmeyen hata: {e}")
        logger.info("Kaldığı yerden devam etmek için: python main.py --resume")
        sys.exit(1)


if __name__ == "__main__":
    main()
