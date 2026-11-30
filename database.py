import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

# Veritabanı dosyasının kaydedileceği yol
DB_PATH = Path(__file__).parent / "trentsepet.db"

# Seviye 4-5'te olması gereken tüm 9 tablo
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
    """Şema yükseltmesi veya veri sıfırlaması sırasında eski tabloları temizler."""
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
    """9 pazaryeri tablosunu ve büyük veride hızlı sorgulama için indeksleri (INDEX) oluşturur."""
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

    # 3. Ürünler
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

    # 6. Siparişler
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

    # Büyük veride (5.000+ sipariş) JOIN sorgularının milisaniyede çalışması için indeksler
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_urunler_kategori ON urunler(kategori_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_urunler_satici ON urunler(satici_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_siparisler_musteri ON siparisler(musteri_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_siparisler_urun ON siparisler(urun_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_siparisler_tarih ON siparisler(siparis_tarihi);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_kargolar_siparis ON kargolar(siparis_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_iadeler_siparis ON iadeler(siparis_id);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_yorumlar_urun ON musteri_yorumlari(urun_id);")


def seed_small_data(cursor: sqlite3.Cursor) -> None:
    """Küçük Test Modu: Kolayca elle doğrulanabilir 12 siparişlik temel pazaryeri verisini ekler."""
    kategoriler = [
        (1, "Elektronik"),
        (2, "Moda & Giyim"),
        (3, "Ev & Yaşam"),
        (4, "Kozmetik & Kişisel Bakım"),
    ]
    cursor.executemany("INSERT INTO kategoriler (id, kategori_adi) VALUES (?, ?);", kategoriler)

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

    kuponlar = [
        (1, "HOSGELDIN100", 100.0, 500.0, "Yeni Üye Kampanyası"),
        (2, "YAZFIRSATI250", 250.0, 1500.0, "Yaz İndirimi"),
        (3, "MEGA500", 500.0, 3000.0, "Mega Elektronik İndirimi"),
    ]
    cursor.executemany(
        "INSERT INTO indirim_kuponlari (id, kupon_kodu, indirim_tutari, alt_limit, kampanya_adi) VALUES (?, ?, ?, ?, ?);",
        kuponlar,
    )

    siparisler = [
        (1, 1, 1, 2, 2, 250.0, 2250.0, "2026-07-01"),
        (2, 1, 7, 1, None, 0.0, 2400.0, "2026-07-10"),
        (3, 2, 4, 3, 1, 100.0, 1250.0, "2026-07-12"),
        (4, 2, 9, 2, None, 0.0, 760.0, "2026-07-15"),
        (5, 3, 2, 1, None, 0.0, 2100.0, "2026-08-01"),
        (6, 3, 6, 1, 2, 250.0, 1600.0, "2026-08-03"),
        (7, 4, 3, 1, 3, 500.0, 3000.0, "2026-08-10"),
        (8, 4, 4, 4, None, 0.0, 1800.0, "2026-08-14"),
        (9, 4, 10, 2, 1, 100.0, 940.0, "2026-08-20"),
        (10, 5, 8, 1, 3, 500.0, 3700.0, "2026-09-02"),
        (11, 5, 5, 2, None, 0.0, 1900.0, "2026-09-05"),
        (12, 6, 4, 5, 2, 250.0, 2000.0, "2026-09-10"),
    ]
    cursor.executemany(
        """
        INSERT INTO siparisler (id, musteri_id, urun_id, adet, kupon_id, indirim_tutari, toplam_tutar, siparis_tarihi)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        siparisler,
    )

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


def seed_large_data(cursor: sqlite3.Cursor, order_count: int = 5000) -> None:
    """
    Seviye 5 Büyük Ölçekli Pazaryeri Veri Üreteci:
    10 kategori, 25 satıcı mağaza, 100 ürün, 1.000 müşteri ve 5.000 gerçekçi siparişi
    (kargo, iade ve yorumlarıyla birlikte) saniyeler içinde üretir.
    """
    rng = random.Random(42)  # Her çalıştığında birebir aynı tutarlı veriyi üretmesi için sabit tohum

    # 1. 10 Kategori
    kategoriler = [
        (1, "Elektronik"),
        (2, "Moda & Giyim"),
        (3, "Ev & Yaşam"),
        (4, "Kozmetik & Kişisel Bakım"),
        (5, "Spor & Outdoor"),
        (6, "Anne & Bebek"),
        (7, "Kitap & Kırtasiye"),
        (8, "Süpermarket & Gıda"),
        (9, "Ayakkabı & Çanta"),
        (10, "Otomotiv & Yapı Market"),
    ]
    cursor.executemany("INSERT INTO kategoriler (id, kategori_adi) VALUES (?, ?);", kategoriler)

    # 2. 25 Satıcı Mağaza
    sehirler = [
        "İstanbul", "Ankara", "İzmir", "Bursa", "Antalya", "Adana", "Konya",
        "Gaziantep", "Kocaeli", "Mersin", "Kayseri", "Eskişehir", "Samsun",
        "Denizli", "Trabzon", "Sakarya", "Muğla", "Tekirdağ", "Manisa", "Balıkesir",
    ]
    satici_isimleri = [
        ("TeknoMarket A.Ş.", "İstanbul", 9.6, 12.0),
        ("AnadoluModa Mağazası", "Bursa", 9.3, 18.0),
        ("EvimŞahane Ticaret", "Ankara", 8.7, 15.0),
        ("GüzellikAtölyesi", "İzmir", 9.8, 20.0),
        ("UcuzExpress Teknoloji", "İstanbul", 7.2, 12.0),
        ("KuzeySpor Outdoor", "Trabzon", 9.4, 16.0),
        ("EgeOrganik Market", "İzmir", 9.7, 14.0),
        ("MinikAdımlar Bebek", "Ankara", 9.5, 17.0),
        ("KitapKurdu Yayıncılık", "İstanbul", 9.9, 10.0),
        ("AdımŞık Ayakkabı", "Konya", 8.5, 19.0),
        ("OtoPratik Yedek Parça", "Kocaeli", 8.1, 13.0),
        ("TrendStil Tekstil", "Denizli", 9.1, 18.0),
        ("AkdenizEv Dekorasyon", "Antalya", 8.9, 15.0),
        ("MegaElektro Центр", "İstanbul", 7.8, 12.0),
        ("BioDerm Kozmetik", "İstanbul", 9.6, 20.0),
        ("FitLife Spor Ekipmanları", "Bursa", 9.0, 16.0),
        ("KahveGurme Dükkanı", "Eskişehir", 9.8, 14.0),
        ("Çukurova Tekstil", "Adana", 8.3, 18.0),
        ("KayseriMobilya & Ev", "Kayseri", 8.6, 15.0),
        ("DeriSan Çanta", "İzmir", 9.2, 19.0),
        ("HızlıTekno Bilişim", "Ankara", 6.9, 12.0),
        ("BebekDünyası A.Ş.", "İstanbul", 9.4, 17.0),
        ("OfisArt Kırtasiye", "Samsun", 9.3, 11.0),
        ("UstaYapı Market", "Gaziantep", 8.4, 13.0),
        ("ModaPark Giyim", "Mersin", 8.8, 18.0),
    ]
    saticilar = [
        (idx, ad, sehir, puan, kom)
        for idx, (ad, sehir, puan, kom) in enumerate(satici_isimleri, start=1)
    ]
    cursor.executemany(
        "INSERT INTO saticilar (id, satici_adi, sehir, satici_puani, komisyon_orani) VALUES (?, ?, ?, ?, ?);",
        saticilar,
    )

    # 3. 100 Ürün (Her kategoriden 10 ürün)
    kategori_urun_sablonlari = {
        1: [
            ("Kablosuz Bluetooth Kulaklık", 1250.0), ("Mekanik Oyuncu Klavyesi", 2100.0),
            ("Akıllı Saat Pro", 3500.0), ("4K Ultra HD Monitör 27 İnç", 7800.0),
            ("Taşınabilir Hızlı Şarj Powerbank", 850.0), ("Kablosuz Ergonomik Mouse", 650.0),
            ("Gürültü Önleyici Stüdyo Kulaklık", 4200.0), ("1 TB Taşınabilir SSD Disk", 3100.0),
            ("Akıllı Ev Güvenlik Kamerası", 1450.0), ("Bluetooth Taşınabilir Hoparlör", 1600.0),
        ],
        2: [
            ("Oversize Pamuklu Tişört", 450.0), ("Slim Fit Kot Pantolon", 950.0),
            ("Kapüşonlu Sweatshirt", 780.0), ("Keten Yazlık Gömlek", 890.0),
            ("Kışlık Kaşe Kaban", 3200.0), ("Triko Boğazlı Kazak", 680.0),
            ("Bel Kemerli Kumaş Pantolon", 1100.0), ("Su Geçirmez Rüzgarlık Mont", 1950.0),
            ("Pamuklu Eşofman Takımı", 1350.0), ("Çizgili Polo Yaka Tişört", 550.0),
        ],
        3: [
            ("Filtre Kahve Makinesi", 2400.0), ("Ergonomik Çalışma Sandalyesi", 4200.0),
            ("Robot Süpürge Akıllı Haritalı", 9500.0), ("Hava Fritözü Airfryer XXL", 3800.0),
            ("Bambu Kesme Tahtası Seti", 420.0), ("Çelik Termos Bardak 500ml", 580.0),
            ("Pamuklu Çift Kişilik Nevresim Takımı", 1450.0), ("LED Masa Lambası Dokunmatik", 620.0),
            ("Granit Tencere ve Tava Seti", 2900.0), ("Ortopedik Visco Yastık", 750.0),
        ],
        4: [
            ("Nemlendirici Yüz Kremi", 380.0), ("Güneş Koruyucu Krem SPF 50+", 520.0),
            ("C Vitamini Aydınlatıcı Serum", 460.0), ("Keratin Bakım Şampuanı", 310.0),
            ("Hyaluronik Asit Nem Serumu", 490.0), ("Organik Argan Saç Bakım Yağı", 350.0),
            ("Mat Bitişli Likit Ruj", 280.0), ("Odunsu Erkek Parfüm EDP 100ml", 1250.0),
            ("Çiçeksi Kadın Parfüm EDP 100ml", 1350.0), ("Kil Maskesi Gözenek Arındırıcı", 290.0),
        ],
        5: [
            ("Kaymaz Yoga ve Pilates Matı", 480.0), ("Ayarlanabilir Dambıl Seti 20 Kg", 1850.0),
            ("Kamp Çadırı 4 Kişilik Su Geçirmez", 3400.0), ("Katlanır Kamp Sandalyesi", 690.0),
            ("Direnç Bandı Egzersiz Seti", 320.0), ("Outdoor Sırt Çantası 45L", 1450.0),
            ("Paslanmaz Çelik SporcuMatarası", 390.0), ("Uyku Tulumu Termal", 1200.0),
            ("Fitness Eldiveni Bilek Destekli", 260.0), ("Akıllı Atlama İpi Sayaçlı", 310.0),
        ],
        6: [
            ("Bebek Arabası Katlanabilir Travel", 6800.0), ("Organik Pamuk Bebek Tulumu 3'lü", 620.0),
            ("Bebek Bakım Sırt Çantası", 980.0), ("Dijital Ateş Ölçer Temassız", 540.0),
            ("Ahşap Eğitici Blok Oyuncak Seti", 450.0), ("Bebek Telsizi Kameralı", 2300.0),
            ("Ortodontik Silikon Emzik 2'li", 210.0), ("Mama Sandalyesi Yükseklik Ayarlı", 1950.0),
            ("Bebek Şampuanı Göz Yakmayan", 240.0), ("Yumuşak Oyun Halısı Aktiviteli", 1150.0),
        ],
        7: [
            ("Veri Bilimi ve Python Kitabı", 380.0), ("Haftalık Planlayıcı Ajanda", 220.0),
            ("Finansal Özgürlük ve Yatırım Kitabı", 260.0), ("Profesyonel Eskiz Defteri Seti", 310.0),
            ("Renkli Fosforlu Kalem Seti 12'li", 180.0), ("Dünya Klasikleri Roman Seti 10 Kitap", 850.0),
            ("Dolma Kalem Özel Kutulu", 640.0), ("Masaüstü Evrak Düzenleyici", 290.0),
            ("Yapay Zeka ve Gelecek Kitabı", 340.0), ("Akademik Kareli Spiralli Defter 4'lü", 250.0),
        ],
        8: [
            ("Kolombiya Filtre Kahve Çekirdeği 1 Kg", 680.0), ("Soğuk Sıkım Zeytinyağı 2 L", 920.0),
            ("Organik Çiçek Balı 850g", 490.0), ("Antep Fıstığı Ezmesi %100 Doğal", 420.0),
            ("Yeşil Çay Matcha Tozu 100g", 360.0), ("Badem ve Kaju Karışık Kuruyemiş 1 Kg", 540.0),
            ("Glutensiz Yulaf Ezmesi 3'lü Paket", 240.0), ("Bitter Çikolata %80 Kakaolu 6'lı", 310.0),
            ("Bulaşık Makinesi Tableti 100'lü", 460.0), ("Çamaşır Yumuşatıcı Konsantre 4 L", 280.0),
        ],
        9: [
            ("Koşu ve Yürüyüş Ayakkabısı", 1850.0), ("Hakiki Deri Klasik Ayakkabı", 2450.0),
            ("Su Geçirmez Outdoor Bot", 2800.0), ("Günlük Beyaz Sneaker", 1550.0),
            ("Deri Laptop Bölmeli Sırt Çantası", 1650.0), ("Kadın Omuz ve El Çantası", 1200.0),
            ("Tekerlekli Kabin Boy Valiz", 1950.0), ("Hakiki Deri Erkek Cüzdan", 580.0),
            ("Ortopedik Günlük Terlik", 640.0), ("Kanvas Bez Postacı Çantası", 490.0),
        ],
        10: [
            ("Araç İçi Telefon Tutucu Manyetik", 280.0), ("Şarjlı Darbeli Matkap Vidalama", 2250.0),
            ("Araç Süpürgesi Yüksek Vakumlu", 890.0), ("60 Parça Mekanik El Aleti Çantası", 1450.0),
            ("Dijital Lastik Basınç Hava Pompası", 1150.0), ("Araç İçi Yol Kayıt Kamerası Full HD", 1750.0),
            ("Oto Koltuk Kılıfı Tam Takım", 1600.0), ("Lazer Metre Mesafe Ölçer 40m", 980.0),
            ("Seramik Kaplama Oto Cilası", 420.0), ("Akü Takviye Kablosu 600 Amper", 520.0),
        ],
    }

    kategori_saticilari = {
        1: [1, 5, 14, 21],
        2: [2, 12, 18, 25],
        3: [3, 13, 19],
        4: [4, 15],
        5: [6, 16],
        6: [8, 22],
        7: [9, 23],
        8: [7, 17],
        9: [10, 20],
        10: [11, 24],
    }

    urunler = []
    urun_fiyat_map = {}
    urun_kategori_map = {}
    urun_satici_map = {}
    urun_id = 1
    for kat_id, urun_listesi in kategori_urun_sablonlari.items():
        for urun_adi, fiyat in urun_listesi:
            satici_id = rng.choice(kategori_saticilari[kat_id])
            stok = rng.randint(8, 250)
            urunler.append((urun_id, urun_adi, kat_id, satici_id, fiyat, stok))
            urun_fiyat_map[urun_id] = fiyat
            urun_kategori_map[urun_id] = kat_id
            urun_satici_map[urun_id] = satici_id
            urun_id += 1

    cursor.executemany(
        "INSERT INTO urunler (id, urun_adi, kategori_id, satici_id, fiyat, stok) VALUES (?, ?, ?, ?, ?, ?);",
        urunler,
    )

    # 4. 1.000 Müşteri
    isimler = [
        "Ahmet", "Mehmet", "Mustafa", "Ali", "Hüseyin", "İbrahim", "Caner", "Emre", "Burak", "Murat",
        "Fatma", "Ayşe", "Emine", "Hatice", "Zeynep", "Elif", "Merve", "Selin", "Büşra", "Gülşen",
        "Kaan", "Kerem", "Onur", "Tolga", "Serkan", "Deniz", "Ceren", "Ebru", "Pınar", "Gamze",
    ]
    soyisimler = [
        "Yılmaz", "Kaya", "Demir", "Çelik", "Şahin", "Yıldız", "Yıldırım", "Öztürk", "Aydın", "Özdemir",
        "Arslan", "Doğan", "Kılıç", "Aslan", "Çetin", "Kara", "Koç", "Kurt", "Özkan", "Şimşek",
    ]
    sehir_agirliklari = [30, 15, 12, 8, 6, 4, 4, 3, 3, 2, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1]

    baslangic_kayit = datetime(2025, 1, 1)
    musteriler = []
    for m_id in range(1, 1001):
        ad_soyad = f"{rng.choice(isimler)} {rng.choice(soyisimler)}"
        sehir = rng.choices(sehirler, weights=sehir_agirliklari, k=1)[0]
        kayit_gun = rng.randint(0, 360)
        kayit_tarihi = (baslangic_kayit + timedelta(days=kayit_gun)).strftime("%Y-%m-%d")
        musteriler.append((m_id, ad_soyad, sehir, kayit_tarihi))

    cursor.executemany(
        "INSERT INTO musteriler (id, ad_soyad, sehir, kayit_tarihi) VALUES (?, ?, ?, ?);",
        musteriler,
    )

    # 5. 6 İndirim Kuponu
    kuponlar = [
        (1, "HOSGELDIN100", 100.0, 500.0, "Yeni Üye Kampanyası"),
        (2, "YAZFIRSATI250", 250.0, 1500.0, "Yaz İndirimi"),
        (3, "MEGA500", 500.0, 3000.0, "Mega Elektronik İndirimi"),
        (4, "MODA150", 150.0, 800.0, "Sezon Sonu Moda İndirimi"),
        (5, "EFSANE750", 750.0, 5000.0, "Efsane Kasım Kampanyası"),
        (6, "SEPETTE50", 50.0, 300.0, "Hafta Sonu Sepet İndirimi"),
    ]
    cursor.executemany(
        "INSERT INTO indirim_kuponlari (id, kupon_kodu, indirim_tutari, alt_limit, kampanya_adi) VALUES (?, ?, ?, ?, ?);",
        kuponlar,
    )

    # 6. 5.000 Sipariş, Kargo, İade ve Müşteri Yorumu
    kargo_firmalari = ["TrendExpress", "YurtKargo", "ArasLojistik", "HızlıJet Kargo", "MNG Ekspres"]
    kargo_gecikme_olasiligi = {
        "TrendExpress": 0.12,
        "YurtKargo": 0.22,
        "MNG Ekspres": 0.25,
        "ArasLojistik": 0.35,
        "HızlıJet Kargo": 0.55,
    }

    iade_nedenleri = [
        "Beden/Kalıp uyumsuzluğu",
        "Kargo hasarlı ulaştı",
        "Arızalı/Kusurlu ürün",
        "Görseldekiyle farklı ürün geldi",
        "Beklentimi karşılamadı",
    ]

    olumlu_yorumlar = [
        "Harika bir ürün, fiyatını sonuna kadar hak ediyor.",
        "Kargo çok hızlı ulaştı ve paketleme çok özenliydi.",
        "Kalitesi beklentimin çok üzerinde, kesinlikle tavsiye ederim.",
        "Tam istediğim gibi geldi, satıcıya teşekkürler.",
    ]
    orta_yorumlar = [
        "Ürün fena değil ama kargo biraz daha hızlı olabilirdi.",
        "Fiyat/performans olarak idare eder.",
        "Kalitesi güzel fakat kalıbı biraz dar.",
    ]
    olumsuz_yorumlar = [
        "Kargo çok gecikti ve kutusu ezilmiş halde geldi!",
        "Ürün beklediğim kalitede çıkmadı, iade talebi oluşturdum.",
        "Maalesef ürün kusurlu geldi, memnun kalmadım.",
    ]

    siparis_baslangic = datetime(2025, 6, 1)
    siparisler = []
    kargolar = []
    iadeler = []
    yorumlar = []

    iade_id = 1
    yorum_id = 1

    # Kategorilere gerçekçi satış ağırlığı verelim (Moda & Giyim, Elektronik, Ev & Yaşam daha çok satsın)
    urun_id_listesi = list(range(1, len(urunler) + 1))
    urun_agirliklari = []
    for u_id in urun_id_listesi:
        kat = urun_kategori_map[u_id]
        if kat == 2:      # Moda & Giyim
            urun_agirliklari.append(5)
        elif kat == 1:    # Elektronik
            urun_agirliklari.append(4)
        elif kat in (3, 4, 8):
            urun_agirliklari.append(3)
        else:
            urun_agirliklari.append(2)

    for s_id in range(1, order_count + 1):
        m_id = rng.randint(1, 1000)
        u_id = rng.choices(urun_id_listesi, weights=urun_agirliklari, k=1)[0]
        birim_fiyat = urun_fiyat_map[u_id]
        adet = rng.choices([1, 2, 3, 4, 5], weights=[55, 25, 12, 5, 3], k=1)[0]
        ham_tutar = birim_fiyat * adet

        # %35 olasılıkla uygun bir indirim kuponu kullanılsın
        kupon_id = None
        indirim_tutari = 0.0
        if rng.random() < 0.35:
            uygun_kuponlar = [k for k in kuponlar if ham_tutar >= k[3]]
            if uygun_kuponlar:
                secilen_kupon = rng.choice(uygun_kuponlar)
                kupon_id = secilen_kupon[0]
                indirim_tutari = secilen_kupon[2]

        toplam_tutar = max(0.0, ham_tutar - indirim_tutari)
        siparis_dt = siparis_baslangic + timedelta(days=rng.randint(0, 480))
        siparis_tarihi = siparis_dt.strftime("%Y-%m-%d")

        siparisler.append(
            (s_id, m_id, u_id, adet, kupon_id, indirim_tutari, toplam_tutar, siparis_tarihi)
        )

        # Kargo kaydı
        firma = rng.choice(kargo_firmalari)
        tahmini_gun = rng.randint(2, 4)
        if rng.random() < kargo_gecikme_olasiligi[firma]:
            gecikme = rng.randint(1, 6)
            durum = "Gecikmeli Teslim"
        else:
            gecikme = 0
            durum = "Zamanında Teslim"
        gerceklesen_gun = tahmini_gun + gecikme
        kargolar.append((s_id, s_id, firma, tahmini_gun, gerceklesen_gun, gecikme, durum))

        # İade kaydı (~%14 iade oranı; geciken kargolarda veya düşük puanlı satıcılarda biraz daha yüksek)
        satici_id = urun_satici_map[u_id]
        satici_puani = saticilar[satici_id - 1][3]
        iade_olasiligi = 0.10 + (0.08 if gecikme > 2 else 0.0) + (0.10 if satici_puani < 8.0 else 0.0)
        iade_oldu_mu = rng.random() < iade_olasiligi

        if iade_oldu_mu:
            kat_id = urun_kategori_map[u_id]
            if kat_id in (2, 9):
                neden = rng.choices(
                    iade_nedenleri, weights=[55, 10, 10, 15, 10], k=1
                )[0]
            elif gecikme >= 3:
                neden = rng.choices(
                    iade_nedenleri, weights=[5, 50, 20, 10, 15], k=1
                )[0]
            else:
                neden = rng.choices(
                    iade_nedenleri, weights=[10, 25, 35, 15, 15], k=1
                )[0]

            iade_dt = (siparis_dt + timedelta(days=gerceklesen_gun + rng.randint(1, 7))).strftime("%Y-%m-%d")
            iade_durumu = "Onaylandı" if rng.random() < 0.82 else "İncelemede"
            iadeler.append((iade_id, s_id, neden, toplam_tutar, iade_dt, iade_durumu))
            iade_id += 1

        # Müşteri yorumu (~%60 yorum bırakma oranı)
        if rng.random() < 0.60:
            if iade_oldu_mu or gecikme >= 4:
                puan = rng.choices([1, 2, 3], weights=[50, 35, 15], k=1)[0]
                yorum_metni = rng.choice(olumsuz_yorumlar)
            elif gecikme > 0 or satici_puani < 8.2:
                puan = rng.choices([3, 4, 5], weights=[40, 40, 20], k=1)[0]
                yorum_metni = rng.choice(orta_yorumlar)
            else:
                puan = rng.choices([4, 5], weights=[30, 70], k=1)[0]
                yorum_metni = rng.choice(olumlu_yorumlar)

            yorum_dt = (siparis_dt + timedelta(days=gerceklesen_gun + rng.randint(1, 5))).strftime("%Y-%m-%d")
            yorumlar.append((yorum_id, s_id, u_id, m_id, puan, yorum_metni, yorum_dt))
            yorum_id += 1

    cursor.executemany(
        """
        INSERT INTO siparisler (id, musteri_id, urun_id, adet, kupon_id, indirim_tutari, toplam_tutar, siparis_tarihi)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        siparisler,
    )
    cursor.executemany(
        """
        INSERT INTO kargolar (id, siparis_id, kargo_firmasi, tahmini_teslim_gun, gerceklesen_teslim_gun, gecikme_gun, teslimat_durumu)
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """,
        kargolar,
    )
    cursor.executemany(
        """
        INSERT INTO iadeler (id, siparis_id, iade_nedeni, iade_tutari, iade_tarihi, iade_durumu)
        VALUES (?, ?, ?, ?, ?, ?);
        """,
        iadeler,
    )
    cursor.executemany(
        """
        INSERT INTO musteri_yorumlari (id, siparis_id, urun_id, musteri_id, puan, yorum_metni, yorum_tarihi)
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """,
        yorumlar,
    )
    print(f"Seviye 5: {order_count} siparişlik büyük pazaryeri veritabanı başarıyla oluşturuldu!")


def reset_db_with_mode(mode: str = "large") -> None:
    """
    Veritabanını sıfırlayıp seçilen ölçekte ('small' = 12 sipariş veya 'large' = 5.000 sipariş) yeniden kurar.
    """
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        drop_all_tables(cursor)
        create_tables(cursor)
        if mode == "small":
            seed_small_data(cursor)
        else:
            seed_large_data(cursor, order_count=5000)
        conn.commit()


def init_db() -> None:
    """Veritabanını başlatır. Eğer tablo eksikse veya boşsa varsayılan olarak Seviye 5 Büyük Veri (5.000 sipariş) kurar."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        if needs_schema_upgrade(cursor):
            drop_all_tables(cursor)
            create_tables(cursor)
            seed_large_data(cursor, order_count=5000)
            conn.commit()
            return

        create_tables(cursor)
        cursor.execute("SELECT COUNT(*) FROM siparisler;")
        count = cursor.fetchone()[0]
        if count == 0:
            seed_large_data(cursor, order_count=5000)
            conn.commit()


def get_db_schema() -> str:
    """Yapay zeka (LLM) modeline gönderilecek tablo şemalarını metin olarak döndürür."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
        tables = cursor.fetchall()
        return "\n\n".join(table[0] for table in tables if table[0])


if __name__ == "__main__":
    reset_db_with_mode("large")
    print("\n--- Seviye 5: 5.000 Siparişlik Pazaryeri Veritabanı Hazır ---")
