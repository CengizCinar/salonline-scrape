# Salonline.com Ürün Scraper

Salonline.com'daki tüm markaların ürün bilgilerini (indirimli fiyatlar dahil) otomatik olarak toplar ve CSV/Excel formatında kaydeder.

## 🚀 Hızlı Başlangıç

### 1. Bağımlılıkları Kur
```bash
pip install -r requirements.txt
```

### 2. Cookie'leri Ayarla

**Chrome'dan cookie'leri alma:**
1. Chrome'da [salonline.com](https://www.salonline.com) adresine gidin
2. Hesabınıza giriş yapın
3. `F12` → Application → Cookies → `https://www.salonline.com`
4. Cookie'leri `config/cookies.json` dosyasına aşağıdaki formatlardan biriyle yapıştırın:

**Format 1 - JSON Array (önerilen):**
```json
[
    {"name": "cookie_adi", "value": "cookie_degeri"},
    {"name": "session_id", "value": "abc123"}
]
```

**Format 2 - Cookie String:**
DevTools → Console → `document.cookie` yazıp çıktıyı yapıştırın:
```
session_id=abc123; auth_token=xyz789; preferences=dark
```

**Format 3 - Basit JSON:**
```json
{
    "session_id": "abc123",
    "auth_token": "xyz789"
}
```

### 3. Cookie'leri Doğrula
```bash
python main.py --validate-cookies
```

### 4. Çalıştır
```bash
# Tüm markalar
python main.py

# Test: sadece ilk marka, max 5 ürün
python main.py --test

# Belirli bir marka
python main.py --brand "wella"

# Sadece CSV çıktısı
python main.py --output csv
```

## 📋 Komut Satırı Seçenekleri

| Parametre | Açıklama | Örnek |
|-----------|----------|-------|
| `--brand` | Belirli marka filtresi | `--brand "loreal"` |
| `--output` | Çıktı formatı: csv, xlsx, both | `--output csv` |
| `--delay` | İstekler arası bekleme (sn) | `--delay 2.0` |
| `--resume` | Kaldığı yerden devam | `--resume` |
| `--fresh` | Progress sıfırla, baştan başla | `--fresh` |
| `--test` | Test modu (1 marka, 5 ürün) | `--test` |
| `--validate-cookies` | Sadece cookie doğrulama | `--validate-cookies` |
| `--cookies` | Alternatif cookie kaynağı | `--cookies "session=abc"` |

## 📊 Çıktı Alanları

| Alan | Açıklama |
|------|----------|
| `brand_name` | Marka adı |
| `product_name` | Ürün adı |
| `price` | İndirimli/güncel fiyat (€) |
| `original_price` | Orijinal fiyat (varsa) |
| `currency` | Para birimi |
| `volume_size` | Hacim/boyut (ml, g, vb.) |
| `ean` | EAN/barkod numarası |
| `category` | Kategori |
| `subcategory` | Alt kategori |
| `in_stock` | Stok durumu |
| `rating` | Değerlendirme puanı |
| `review_count` | Yorum sayısı |
| `description` | Ürün açıklaması |
| `product_url` | Ürün sayfası linki |
| `image_url` | Ürün görseli linki |

## 🔄 Devam Etme (Resume)

Scraper herhangi bir nedenle durursa:
```bash
# Ctrl+C ile durdurursanız progress otomatik kaydedilir
python main.py --resume
```

## 📁 Dosya Yapısı

```
salononline-scraper/
├── config/
│   ├── cookies.json      ← Cookie'lerinizi buraya yapıştırın
│   └── settings.py       ← Ayarlar (delay, retry vb.)
├── scraper/
│   ├── brand_collector.py
│   ├── product_collector.py
│   ├── product_scraper.py
│   ├── cookie_manager.py
│   └── utils.py
├── output/               ← CSV/Excel çıktıları
├── logs/                 ← Log dosyaları
├── main.py               ← Ana script
├── requirements.txt
└── README.md
```

## ⚙️ Ayarlar

`config/settings.py` dosyasından ayarlayabileceğiniz parametreler:

- `REQUEST_DELAY`: İstekler arası bekleme (default: 1.0 sn)
- `MAX_RETRIES`: Hata durumunda tekrar deneme sayısı (default: 3)
- `RETRY_DELAY`: Tekrar denemeler arası bekleme (default: 5 sn)

## ⚠️ Önemli Notlar

- Cookie'ler belirli bir süre sonra geçerliliğini yitirir. Fiyatlar görünmüyorsa cookie'leri yenileyin.
- Çok hızlı istek atmaktan kaçının, `--delay 2.0` ile güvenli bir hız kullanabilirsiniz.
- İlk çalıştırmada `--test` modunu kullanarak her şeyin düzgün çalıştığından emin olun.
