import sqlite3
from pathlib import Path

# Veritabanı dosyasının kaydedileceği yol
DB_PATH = Path(__file__).parent / "trentsepet.db"


def create_tables(cursor: sqlite3.Cursor) -> None:
    """Seviye 1 için 4 temel tabloyu (Kategoriler, Ürünler, Müşteriler, Siparişler) oluşturur."""
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS kategoriler (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kategori_adi TEXT NOT NULL
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS urunler (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        urun_adi TEXT NOT NULL,
        kategori_id INTEGER NOT NULL,
        fiyat REAL NOT NULL,
        stok INTEGER NOT NULL,
        FOREIGN KEY (kategori_id) REFERENCES kategoriler (id)
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS musteriler (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ad_soyad TEXT NOT NULL,
        sehir TEXT NOT NULL,
        kayit_tarihi TEXT NOT NULL
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS siparisler (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        musteri_id INTEGER NOT NULL,
        urun_id INTEGER NOT NULL,
        adet INTEGER NOT NULL,
        toplam_tutar REAL NOT NULL,
        siparis_tarihi TEXT NOT NULL,
        FOREIGN KEY (musteri_id) REFERENCES musteriler (id),
        FOREIGN KEY (urun_id) REFERENCES urunler (id)
    );
    """)


def seed_data(cursor: sqlite3.Cursor) -> None:
    """Tablolar boşsa örnek e-ticaret verilerini ekler."""
    cursor.execute("SELECT COUNT(*) FROM kategoriler;")
    if cursor.fetchone()[0] > 0:
        print("Veritabanında zaten veri var, örnek veri ekleme adımı atlandı.")
        return

    # 1. Kategoriler
    kategoriler = [
        (1, "Elektronik"),
        (2, "Moda & Giyim"),
        (3, "Ev & Yaşam"),
        (4, "Kozmetik & Kişisel Bakım"),
    ]
    cursor.executemany("INSERT INTO kategoriler (id, kategori_adi) VALUES (?, ?);", kategoriler)

    # 2. Ürünler (id, urun_adi, kategori_id, fiyat, stok)
    urunler = [
        (1, "Kablosuz Bluetooth Kulaklık", 1, 1250.0, 45),
        (2, "Mekanik Oyuncu Klavyesi", 1, 2100.0, 20),
        (3, "Akıllı Saat Pro", 1, 3500.0, 15),
        (4, "Oversize Pamuklu Tişört", 2, 450.0, 100),
        (5, "Slim Fit Kot Pantolon", 2, 950.0, 60),
        (6, "Koşu ve Yürüyüş Ayakkabısı", 2, 1850.0, 30),
        (7, "Filtre Kahve Makinesi", 3, 2400.0, 25),
        (8, "Ergonomik Çalışma Sandalyesi", 3, 4200.0, 10),
        (9, "Nemlendirici Yüz Kremi", 4, 380.0, 80),
        (10, "Güneş Koruyucu Krem SPF 50+", 4, 520.0, 75),
    ]
    cursor.executemany(
        "INSERT INTO urunler (id, urun_adi, kategori_id, fiyat, stok) VALUES (?, ?, ?, ?, ?);",
        urunler,
    )

    # 3. Müşteriler (id, ad_soyad, sehir, kayit_tarihi)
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

    # 4. Siparişler (id, musteri_id, urun_id, adet, toplam_tutar, siparis_tarihi)
    siparisler = [
        (1, 1, 1, 2, 2500.0, "2026-07-01"),   # Ahmet -> 2x Kulaklık (Elektronik)
        (2, 1, 7, 1, 2400.0, "2026-07-10"),   # Ahmet -> 1x Kahve Makinesi (Ev & Yaşam)
        (3, 2, 4, 3, 1350.0, "2026-07-12"),   # Ayşe -> 3x Tişört (Moda & Giyim)
        (4, 2, 9, 2, 760.0, "2026-07-15"),    # Ayşe -> 2x Yüz Kremi (Kozmetik)
        (5, 3, 2, 1, 2100.0, "2026-08-01"),   # Mehmet -> 1x Klavye (Elektronik)
        (6, 3, 6, 1, 1850.0, "2026-08-03"),   # Mehmet -> 1x Ayakkabı (Moda & Giyim)
        (7, 4, 3, 1, 3500.0, "2026-08-10"),   # Zeynep -> 1x Akıllı Saat (Elektronik)
        (8, 4, 4, 4, 1800.0, "2026-08-14"),   # Zeynep -> 4x Tişört (Moda & Giyim)
        (9, 4, 10, 2, 1040.0, "2026-08-20"),  # Zeynep -> 2x Güneş Kremi (Kozmetik)
        (10, 5, 8, 1, 4200.0, "2026-09-02"),  # Caner -> 1x Çalışma Sandalyesi (Ev & Yaşam)
        (11, 5, 5, 2, 1900.0, "2026-09-05"),  # Caner -> 2x Kot Pantolon (Moda & Giyim)
        (12, 6, 4, 5, 2250.0, "2026-09-10"),  # Elif -> 5x Tişört (Moda & Giyim)
    ]
    cursor.executemany(
        """
        INSERT INTO siparisler (id, musteri_id, urun_id, adet, toplam_tutar, siparis_tarihi)
        VALUES (?, ?, ?, ?, ?, ?);
        """,
        siparisler,
    )
    print("Örnek veriler başarıyla eklendi!")


def init_db() -> None:
    """Veritabanını başlatır, tabloları oluşturur ve örnek verileri yükler."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        create_tables(cursor)
        seed_data(cursor)
        conn.commit()
    print(f"Veritabanı hazır: {DB_PATH}")


def get_db_schema() -> str:
    """Yapay zeka (LLM) modeline gönderilecek tablo şemalarını metin olarak döndürür."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
        tables = cursor.fetchall()
        return "\n\n".join(table[0] for table in tables if table[0])


if __name__ == "__main__":
    init_db()
    print("\n--- Oluşturulan Tablo Şemaları ---")
    print(get_db_schema())
