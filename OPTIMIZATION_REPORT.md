# SalonOnline Scraper Hızlandırma ve Optimizasyon Raporu

Bu rapor, mevcut `salononline-scraper` projesinin performans darboğazlarını analiz etmek ve kazıma (scraping) hızını artırmak için uygulanabilecek stratejileri sunar.

## 1. Mevcut Durum Analizi (Darboğazlar)

Şu anki mimari "Senkron ve Sıralı" bir yapıdadır. Bu durum aşağıdaki kısıtlamalara yol açmaktadır:

*   **Düşük Eşzamanlılık (Concurrency):** `ThreadPoolExecutor` kullanılıyor ancak sadece 4 iş parçacığı (worker) ile sınırlı. Markalar sırayla işleniyor, bu da bir marka biterken diğerinin beklemesine neden oluyor.
*   **Sıralı Sayfalama (Sequential Pagination):** Ürün linkleri toplanırken her sayfa bir öncekinin bitmesini bekliyor. Çok sayfalı markalarda bu süreç ciddi zaman kaybı.
*   **Bloke Edici G/Ç (Blocking I/O):** `requests` kütüphanesi ve `time.sleep` kullanımı, ağ yanıtı beklenirken işlemcinin boşta kalmasına neden oluyor.
*   **Yetersiz Veri Yazma Stratejisi:** Veriler bellekte biriktirilip marka sonunda topluca CSV'ye yazılıyor. Bu hem bellek kullanımını artırıyor hem de olası bir hatada o markaya ait tüm verilerin kaybına yol açabiliyor.

---

## 2. Önerilen Optimizasyon Stratejileri

### A. Asenkron Mimariye Geçiş (asyncio + httpx)
En büyük hız artışı, senkron yapıdan asenkron yapıya geçilerek sağlanacaktır.
*   **httpx:** `requests` yerine asenkron destekli `httpx` kullanılmalı.
*   **asyncio:** Tüm ağ istekleri `asyncio.gather` veya bir görev kuyruğu (Task Queue) ile yönetilmelidir. Bu sayede aynı anda yüzlerce istek yapılabilir.

### B. Global Görev Kuyruğu (Task Queue)
Marka bazlı döngü yerine, tüm ürün linklerini içeren bir havuz oluşturulmalıdır.
*   Tüm işçiler (workers) bu havuzdan sürekli iş çekmelidir. Bir markanın ürünleri biter bitmez beklemeden diğer markaya geçiş sağlanır.
*   `asyncio.Semaphore` kullanılarak sunucuya yapılacak eşzamanlı istek sayısı (örneğin 20-50 arası) sınırlandırılmalıdır.

### C. Paralel Sayfalama (Parallel Discovery)
Ürün linklerini toplarken:
*   İlk sayfadan toplam sayfa sayısı çekilmeli.
*   Diğer tüm sayfalar (Sayfa 2, 3, 4...) aynı anda asenkron olarak taranmalıdır.

### D. Akışkan Veri Yazımı (Streaming Writes)
*   **Pandas Yerine csv.DictWriter:** Veriler bellekte biriktirilmemeli. Her başarılı ürün taramasından sonra veri anında CSV dosyasına satır satır yazılmalıdır.
*   Bu sayede bellek kullanımı minimize edilir ve program kapansa bile o ana kadar taranan veriler korunur.

### E. Akıllı Gecikme ve Hız Sınırlama (Rate Limiting)
*   `time.sleep` yerine asenkron `asyncio.sleep` kullanılmalı.
*   Sabit bekleme süreleri yerine, sunucunun yanıt verme hızına göre dinamikleşen bir "Token Bucket" algoritması ile hız sınırlandırması yapılmalıdır.

---

## 3. Tahmini Performans Kazanımı

| Yöntem | Mevcut Hız | Hedeflenen Hız | Tahmini Artış |
| :--- | :--- | :--- | :--- |
| **Sayfalama** | 1 sayfa / sn | 10+ sayfa / sn | ~10 kat |
| **Ürün Tarama** | 4 ürün / sn | 30-50 ürün / sn | ~10-12 kat |
| **Toplam Süre** | ~5-6 saat | ~30-45 dakika | **~8-10 kat** |

## 4. Uygulama Adımları (Yol Haritası)

1.  **Bağımlılıkları Güncelle:** `requirements.txt` dosyasına `httpx` ve `aiofiles` ekle.
2.  **Base Scraper'ı Async Yap:** `utils.py` içindeki istek yapma ve gecikme fonksiyonlarını `async` hale getir.
3.  **Collector'ları Güncelle:** `product_collector.py` içindeki sayfalama mantığını paralel hale getir.
4.  **Ana Döngüyü Yeniden Yaz:** `main.py` içindeki `ThreadPoolExecutor` yapısını kaldırıp `asyncio.run()` ile başlatılan bir asenkron döngü kur.
5.  **Veri Kaydetme:** CSV yazma işlemini her ürün için anlık yapacak şekilde `main.py`'da güncelle.
