import sqlite3
from pathlib import Path

# Veritabanı dosyasının kaydedileceği yol
DB_PATH = Path(__file__).parent / "trentsepet.db"

# Seviye 4'te olması gereken tüm 9 tablo
REQUIRED_TABLES = {
    "kategoriler",
    "saticilar",
    "urunler",
    "musteriler",
    "indirim_kuponlari",
    "siparisler",
    "kargolar",
    "iadeler",
    "musteri_yorumlari",
}


def needs_schema_upgrade(cursor: sqlite3.Cursor) -> bool:
    """Eğer veritabanı eski (Seviye 1 - 4 tablolu) versiyondaysa True döndürür."""
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
    existing_tables = {row[0] for row in cursor.fetchall()}
    return not REQUIRED_TABLES.issubset(existing_tables)


def drop_all_tables(cursor: sqlite3.Cursor) -> None:
    """Şema yükseltmesi sırasında eski tabloları temizler."""
    for table in [
        "musteri_yorumlari",
        "iadeler",
        "kargolar",
        "siparisler",
        "indirim_kuponlari",
        "urunler",
        "musteriler",
        "saticilar",
        "kategoriler",
    ]:
        cursor.execute(f"DROP TABLE IF EXISTS {table};")


def create_tables(cursor: sqlite3.Cursor) -> None:
    """Seviye 4 için 9 pazaryeri tablosunu oluşturur."""
    # 1. Kategoriler
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS kategoriler (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kategori_adi TEXT NOT NULL
    );
    """)

    # 2. Satıcılar (Pazaryeri mağazaları ve puanları)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS saticilar (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        satici_adi TEXT NOT NULL,
        sehir TEXT NOT NULL,
        satici_puani REAL NOT NULL,
        komisyon_orani REAL NOT NULL
    );
    """)

    # 3. Ürünler (Artık her ürünün bir satıcısı var: satici_id)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS urunler (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        urun_adi TEXT NOT NULL,
        kategori_id INTEGER NOT NULL,
        satici_id INTEGER NOT NULL,
        fiyat REAL NOT NULL,
        stok INTEGER NOT NULL,
        FOREIGN KEY (kategori_id) REFERENCES kategoriler (id),
        FOREIGN KEY (satici_id) REFERENCES saticilar (id)
    );
    """)

    # 4. Müşteriler
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS musteriler (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ad_soyad TEXT NOT NULL,
        sehir TEXT NOT NULL,
        kayit_tarihi TEXT NOT NULL
    );
    """)

    # 5. İndirim Kuponları
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS indirim_kuponlari (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kupon_kodu TEXT NOT NULL,
        indirim_tutari REAL NOT NULL,
        alt_limit REAL NOT NULL,
        kampanya_adi TEXT NOT NULL
    );
    """)

    # 6. Siparişler (Kupon kullanımı ve indirim tutarı dahil)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS siparisler (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        musteri_id INTEGER NOT NULL,
        urun_id INTEGER NOT NULL,
        adet INTEGER NOT NULL,
        kupon_id INTEGER,
        indirim_tutari REAL NOT NULL DEFAULT 0.0,
        toplam_tutar REAL NOT NULL,
        siparis_tarihi TEXT NOT NULL,
        FOREIGN KEY (musteri_id) REFERENCES musteriler (id),
        FOREIGN KEY (urun_id) REFERENCES urunler (id),
        FOREIGN KEY (kupon_id) REFERENCES indirim_kuponlari (id)
    );
    """)

    # 7. Kargo ve Lojistik Gecikmeleri
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS kargolar (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        siparis_id INTEGER NOT NULL,
        kargo_firmasi TEXT NOT NULL,
        tahmini_teslim_gun INTEGER NOT NULL,
        gerceklesen_teslim_gun INTEGER NOT NULL,
        gecikme_gun INTEGER NOT NULL,
        teslimat_durumu TEXT NOT NULL,
        FOREIGN KEY (siparis_id) REFERENCES siparisler (id)
    );
    """)

    # 8. İade Nedenleri
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS iadeler (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        siparis_id INTEGER NOT NULL,
        iade_nedeni TEXT NOT NULL,
        iade_tutari REAL NOT NULL,
        iade_tarihi TEXT NOT NULL,
        iade_durumu TEXT NOT NULL,
        FOREIGN KEY (siparis_id) REFERENCES siparisler (id)
    );
    """)

    # 9. Müşteri Yorumları ve Yıldız Puanları (1-5 Yıldız)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS musteri_yorumlari (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        siparis_id INTEGER NOT NULL,
        urun_id INTEGER NOT NULL,
        musteri_id INTEGER NOT NULL,
        puan INTEGER NOT NULL,
        yorum_metni TEXT NOT NULL,
        yorum_tarihi TEXT NOT NULL,
        FOREIGN KEY (siparis_id) REFERENCES siparisler (id),
        FOREIGN KEY (urun_id) REFERENCES urunler (id),
        FOREIGN KEY (musteri_id) REFERENCES musteriler (id)
    );
    """)


def seed_data(cursor: sqlite3.Cursor) -> None:
    """Tablolar boşsa 9 pazaryeri tablosuna zengin örnek veriler ekler."""
    cursor.execute("SELECT COUNT(*) FROM kategoriler;")
    if cursor.fetchone()[0] > 0:
        return

    # 1. Kategoriler
    kategoriler = [
        (1, "Elektronik"),
        (2, "Moda & Giyim"),
        (3, "Ev & Yaşam"),
        (4, "Kozmetik & Kişisel Bakım"),
    ]
    cursor.executemany("INSERT INTO kategoriler (id, kategori_adi) VALUES (?, ?);", kategoriler)

    # 2. Satıcılar (id, satici_adi, sehir, satici_puani, komisyon_orani)
    saticilar = [
        (1, "TeknoMarket A.Ş.", "İstanbul", 9.6, 12.0),
        (2, "AnadoluModa Mağazası", "Bursa", 9.2, 18.0),
        (3, "EvimŞahane Ticaret", "Ankara", 8.4, 15.0),
        (4, "GüzellikAtölyesi", "İzmir", 9.8, 20.0),
        (5, "UcuzExpress Teknoloji", "İstanbul", 7.1, 12.0),
    ]
    cursor.executemany(
        "INSERT INTO saticilar (id, satici_adi, sehir, satici_puani, komisyon_orani) VALUES (?, ?, ?, ?, ?);",
        saticilar,
    )

    # 3. Ürünler (id, urun_adi, kategori_id, satici_id, fiyat, stok)
    urunler = [
        (1, "Kablosuz Bluetooth Kulaklık", 1, 1, 1250.0, 45),
        (2, "Mekanik Oyuncu Klavyesi", 1, 5, 2100.0, 20),
        (3, "Akıllı Saat Pro", 1, 1, 3500.0, 15),
        (4, "Oversize Pamuklu Tişört", 2, 2, 450.0, 100),
        (5, "Slim Fit Kot Pantolon", 2, 2, 950.0, 60),
        (6, "Koşu ve Yürüyüş Ayakkabısı", 2, 2, 1850.0, 30),
        (7, "Filtre Kahve Makinesi", 3, 3, 2400.0, 25),
        (8, "Ergonomik Çalışma Sandalyesi", 3, 3, 4200.0, 10),
        (9, "Nemlendirici Yüz Kremi", 4, 4, 380.0, 80),
        (10, "Güneş Koruyucu Krem SPF 50+", 4, 4, 520.0, 75),
    ]
    cursor.executemany(
        "INSERT INTO urunler (id, urun_adi, kategori_id, satici_id, fiyat, stok) VALUES (?, ?, ?, ?, ?, ?);",
        urunler,
    )

    # 4. Müşteriler
    musteriler = [
        (1, "Ahmet Yılmaz", "İstanbul", "2026-01-15"),
        (2, "Ayşe Kaya", "Ankara", "2026-02-10"),
        (3, "Mehmet Demir", "İzmir", "2026-03-05"),
        (4, "Zeynep Çelik", "İstanbul", "2026-04-20"),
        (5, "Caner Şahin", "Bursa", "2026-05-12"),
        (6, "Elif Yıldız", "Antalya", "2026-06-01"),
    ]
    cursor.executemany(
        "INSERT INTO musteriler (id, ad_soyad, sehir, kayit_tarihi) VALUES (?, ?, ?, ?);",
        musteriler,
    )

    # 5. İndirim Kuponları (id, kupon_kodu, indirim_tutari, alt_limit, kampanya_adi)
    kuponlar = [
        (1, "HOSGELDIN100", 100.0, 500.0, "Yeni Üye Kampanyası"),
        (2, "YAZFIRSATI250", 250.0, 1500.0, "Yaz İndirimi"),
        (3, "MEGA500", 500.0, 3000.0, "Mega Elektronik İndirimi"),
    ]
    cursor.executemany(
        "INSERT INTO indirim_kuponlari (id, kupon_kodu, indirim_tutari, alt_limit, kampanya_adi) VALUES (?, ?, ?, ?, ?);",
        kuponlar,
    )

    # 6. Siparişler (id, musteri_id, urun_id, adet, kupon_id, indirim_tutari, toplam_tutar, siparis_tarihi)
    siparisler = [
        (1, 1, 1, 2, 2, 250.0, 2250.0, "2026-07-01"),    # Ahmet -> 2x Kulaklık (250 TL kuponlu)
        (2, 1, 7, 1, None, 0.0, 2400.0, "2026-07-10"),   # Ahmet -> 1x Kahve Makinesi
        (3, 2, 4, 3, 1, 100.0, 1250.0, "2026-07-12"),    # Ayşe -> 3x Tişört (100 TL kuponlu)
        (4, 2, 9, 2, None, 0.0, 760.0, "2026-07-15"),    # Ayşe -> 2x Yüz Kremi
        (5, 3, 2, 1, None, 0.0, 2100.0, "2026-08-01"),   # Mehmet -> 1x Klavye (UcuzExpress)
        (6, 3, 6, 1, 2, 250.0, 1600.0, "2026-08-03"),    # Mehmet -> 1x Ayakkabı (250 TL kuponlu)
        (7, 4, 3, 1, 3, 500.0, 3000.0, "2026-08-10"),    # Zeynep -> 1x Akıllı Saat (500 TL kuponlu)
        (8, 4, 4, 4, None, 0.0, 1800.0, "2026-08-14"),   # Zeynep -> 4x Tişört
        (9, 4, 10, 2, 1, 100.0, 940.0, "2026-08-20"),    # Zeynep -> 2x Güneş Kremi
        (10, 5, 8, 1, 3, 500.0, 3700.0, "2026-09-02"),   # Caner -> 1x Çalışma Sandalyesi
        (11, 5, 5, 2, None, 0.0, 1900.0, "2026-09-05"),  # Caner -> 2x Kot Pantolon
        (12, 6, 4, 5, 2, 250.0, 2000.0, "2026-09-10"),   # Elif -> 5x Tişört
    ]
    cursor.executemany(
        """
        INSERT INTO siparisler (id, musteri_id, urun_id, adet, kupon_id, indirim_tutari, toplam_tutar, siparis_tarihi)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        siparisler,
    )

    # 7. Kargolar (id, siparis_id, kargo_firmasi, tahmini_teslim_gun, gerceklesen_teslim_gun, gecikme_gun, teslimat_durumu)
    kargolar = [
        (1, 1, "TrendExpress", 2, 2, 0, "Zamanında Teslim"),
        (2, 2, "ArasLojistik", 3, 6, 3, "Gecikmeli Teslim"),
        (3, 3, "TrendExpress", 2, 2, 0, "Zamanında Teslim"),
        (4, 4, "YurtKargo", 3, 3, 0, "Zamanında Teslim"),
        (5, 5, "HızlıJet Kargo", 2, 7, 5, "Gecikmeli Teslim"),
        (6, 6, "YurtKargo", 3, 4, 1, "Gecikmeli Teslim"),
        (7, 7, "TrendExpress", 2, 2, 0, "Zamanında Teslim"),
        (8, 8, "ArasLojistik", 3, 5, 2, "Gecikmeli Teslim"),
        (9, 9, "TrendExpress", 2, 2, 0, "Zamanında Teslim"),
        (10, 10, "HızlıJet Kargo", 3, 8, 5, "Gecikmeli Teslim"),
        (11, 11, "YurtKargo", 3, 3, 0, "Zamanında Teslim"),
        (12, 12, "HızlıJet Kargo", 2, 5, 3, "Gecikmeli Teslim"),
    ]
    cursor.executemany(
        """
        INSERT INTO kargolar (id, siparis_id, kargo_firmasi, tahmini_teslim_gun, gerceklesen_teslim_gun, gecikme_gun, teslimat_durumu)
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """,
        kargolar,
    )

    # 8. İadeler (id, siparis_id, iade_nedeni, iade_tutari, iade_tarihi, iade_durumu)
    iadeler = [
        (1, 2, "Kargo hasarlı ulaştı", 2400.0, "2026-07-18", "Onaylandı"),
        (2, 3, "Beden/Kalıp uyumsuzluğu", 450.0, "2026-07-20", "Onaylandı"),
        (3, 5, "Arızalı/Kusurlu ürün", 2100.0, "2026-08-10", "Onaylandı"),
        (4, 6, "Beden/Kalıp uyumsuzluğu", 1600.0, "2026-08-12", "Onaylandı"),
        (5, 10, "Kargo hasarlı ulaştı", 3700.0, "2026-09-12", "İncelemede"),
        (6, 11, "Beden/Kalıp uyumsuzluğu", 950.0, "2026-09-14", "Onaylandı"),
    ]
    cursor.executemany(
        """
        INSERT INTO iadeler (id, siparis_id, iade_nedeni, iade_tutari, iade_tarihi, iade_durumu)
        VALUES (?, ?, ?, ?, ?, ?);
        """,
        iadeler,
    )

    # 9. Müşteri Yorumları (id, siparis_id, urun_id, musteri_id, puan, yorum_metni, yorum_tarihi)
    yorumlar = [
        (1, 1, 1, 1, 5, "Ses kalitesi harika ve şarjı çok uzun gidiyor.", "2026-07-04"),
        (2, 2, 7, 1, 2, "Kahve makinesi kargoda kırık geldi, iade ettim.", "2026-07-17"),
        (3, 3, 4, 2, 4, "Kumaşı çok güzel ama kalıbı biraz dar.", "2026-07-16"),
        (4, 4, 9, 2, 5, "Cildimi yumuşacık yaptı, kesinlikle tavsiye ederim.", "2026-07-19"),
        (5, 5, 2, 3, 1, "Klavyenin bazı tuşları basmıyor ve kargo 5 gün gecikti!", "2026-08-09"),
        (6, 6, 6, 3, 3, "Ayakkabı rahat ama numarası küçük geldi.", "2026-08-08"),
        (7, 7, 3, 4, 5, "Akıllı saat tam fiyat/performans ürünü, çok hızlı ulaştı.", "2026-08-13"),
        (8, 8, 4, 4, 5, "Tam istediğim gibi oversize duruyor.", "2026-08-18"),
        (9, 9, 10, 4, 5, "Yağlı his bırakmayan mükemmel bir güneş kremi.", "2026-08-24"),
        (10, 10, 8, 5, 2, "Sandalye çok geç geldi ve kolçağı çizikti.", "2026-09-11"),
    ]
    cursor.executemany(
        """
        INSERT INTO musteri_yorumlari (id, siparis_id, urun_id, musteri_id, puan, yorum_metni, yorum_tarihi)
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """,
        yorumlar,
    )
    print("Seviye 4: 9 pazaryeri tablosu ve örnek veriler başarıyla yüklendi!")


def init_db() -> None:
    """Veritabanını başlatır. Eski 4 tablolu şema varsa otomatik olarak 9 tablolu Seviye 4 şemasına yükseltir."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        if needs_schema_upgrade(cursor):
            print("Veritabanı Seviye 4 (9 Tablolu Pazaryeri Şeması) versiyonuna yükseltiliyor...")
            drop_all_tables(cursor)
        create_tables(cursor)
        seed_data(cursor)
        conn.commit()


def get_db_schema() -> str:
    """Yapay zeka (LLM) modeline gönderilecek tablo şemalarını metin olarak döndürür."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
        tables = cursor.fetchall()
        return "\n\n".join(table[0] for table in tables if table[0])


if __name__ == "__main__":
    init_db()
    print("\n--- Seviye 4: Oluşturulan 9 Pazaryeri Tablo Şeması ---")
    print(get_db_schema())
