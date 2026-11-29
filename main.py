import json
import re
import sqlite3
import urllib.request
from database import DB_PATH, get_db_schema, init_db

# Bilgisayarımızda yerel çalışan Ollama sunucu adresi ve indirdiğimiz model
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5-coder:7b"

# Güvenlik Kalkanı: Veritabanını değiştirebilecek veya silebilecek yasaklı SQL komutları
FORBIDDEN_SQL_KEYWORDS = {
    "DROP",
    "DELETE",
    "UPDATE",
    "INSERT",
    "ALTER",
    "TRUNCATE",
    "REPLACE",
    "CREATE",
    "ATTACH",
    "DETACH",
    "PRAGMA",
}


def ask_ollama(prompt: str) -> str:
    """Yerel çalışan Ollama modeline metin (prompt) gönderir ve cevabını döndürür."""
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.0  # SQL yazarken yaratıcılık değil, tam doğruluk istiyoruz
        },
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL,
        data=data,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as response:
        result = json.loads(response.read().decode("utf-8"))
        return result.get("response", "").strip()


def clean_sql(raw_response: str) -> str:
    """Modelin cevabındaki ```sql ... ``` işaretlerini temizleyip saf SQL sorgusunu alır."""
    match = re.search(r"```(?:sql)?\s*(.*?)\s*```", raw_response, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return raw_response.strip()


def validate_sql_safety(sql_query: str) -> tuple[bool, str]:
    """
    🛡️ GÜVENLİK KALKANI:
    Üretilen SQL sorgusunun sadece veri okuma (SELECT / WITH) yaptığından emin olur.
    Veri silme veya değiştirme (DROP, DELETE, UPDATE vb.) girişimlerini engeller.
    """
    cleaned = sql_query.strip()
    if not cleaned:
        return False, "Üretilen SQL sorgusu boş."

    # Birden fazla noktalı virgülle zincirleme komut (SQL Injection) kontrolü
    statements = [s.strip() for s in cleaned.split(";") if s.strip()]
    if len(statements) > 1:
        return False, "Güvenlik nedeniyle tek seferde birden fazla SQL komutu çalıştırılamaz."

    # İlk kelimenin SELECT veya WITH olması zorunludur
    words = re.findall(r"\b[A-Za-z_]+\b", cleaned.upper())
    if not words or words[0] not in {"SELECT", "WITH"}:
        return False, "Güvenlik Engeli: Asistan yalnızca veri okuma (SELECT) sorguları çalıştırabilir!"

    # Yasaklı kelimelerden biri sorgu içinde geçiyor mu?
    for word in words:
        if word in FORBIDDEN_SQL_KEYWORDS:
            return False, f"Güvenlik Engeli: `{word}` komutu veritabanı güvenliği için yasaklanmıştır!"

    return True, "Güvenli"


def question_to_sql(question: str, schema: str) -> str:
    """1. ADIM: Kullanıcının Türkçe sorusunu veritabanı şemasına bakarak SQL sorgusuna çevirir."""
    prompt = f"""Sen uzman bir SQLite veri analistisin.
Aşağıda bir e-ticaret ve pazaryeri veritabanının 9 tablosunun şemaları verilmiştir:

{schema}

Tablolar Arası İlişkiler ve Önemli Kurallar:
1. Kullanıcının sorusunu yanıtlamak için SADECE geçerli bir SQLite SELECT sorgusu yaz. Açıklama yazma.
2. Kullanıcı veritabanını silmek, güncellemek veya yeni kayıt eklemek isterse bile ASLA DELETE, DROP, UPDATE, INSERT yazma.
3. Satışlar `siparisler` tablosunda tutulur (`urunler` tablosu ürün kataloğudur).
4. "En çok satılan kategori" veya "En çok satılan ürün" gibi satış miktarı sorularında MUTLAKA `siparisler` tablosunu kullan ve `SUM(siparisler.adet)` hesapla.
   - Kategori satışları için: `siparisler` -> `urunler` (`siparisler.urun_id = urunler.id`) -> `kategoriler` (`urunler.kategori_id = kategoriler.id`) JOIN yap.
5. "Ciro / gelir / harcama" sorulursa `SUM(siparisler.toplam_tutar)` hesapla.
6. Satıcı analizlerinde: `urunler.satici_id = saticilar.id` bağlantısını kullan. Satıcı puanı `saticilar.satici_puani` sütunundadır.
7. Kargo ve gecikme analizlerinde: `kargolar` tablosunu kullan (`kargolar.siparis_id = siparisler.id`). Gecikme süresi `kargolar.gecikme_gun` sütunundadır (`gecikme_gun > 0` geciken kargolardır).
8. İade analizlerinde: `iadeler` tablosunu kullan (`iadeler.siparis_id = siparisler.id`). İade sebebi `iadeler.iade_nedeni`, iade tutarı `iadeler.iade_tutari` sütunundadır.
9. Müşteri yorumları ve ürün yıldız puanı analizlerinde: `musteri_yorumlari` tablosunu kullan (`musteri_yorumlari.urun_id = urunler.id`). Yıldız puanı `musteri_yorumlari.puan` (1-5 arası) sütunundadır.
10. İndirim kuponu analizlerinde: `indirim_kuponlari` (`siparisler.kupon_id = indirim_kuponlari.id`) ve `siparisler.indirim_tutari` sütunlarını kullan.

İş Terimleri Sözlüğü (Bu tanımlara KESİNLİKLE uy):
- "Sipariş sayısı", "toplam sipariş", "toplam sipariş adedi", "kaç sipariş" = sipariş kaydı sayısıdır: `SELECT COUNT(*) FROM siparisler`
- "Satılan ürün adedi", "kaç ürün satıldı", "satış miktarı" = satılan ürün parça sayısıdır: `SELECT SUM(adet) FROM siparisler`
- "Ciro", "brüt ciro", "toplam satış tutarı" = `SELECT SUM(toplam_tutar) FROM siparisler`
- "Net ciro" = ciro eksi SADECE onaylanmış iadeler:
  `SELECT (SELECT SUM(toplam_tutar) FROM siparisler) - (SELECT COALESCE(SUM(iade_tutari), 0) FROM iadeler WHERE iade_durumu = 'Onaylandı') AS net_ciro`

Kullanıcının Sorusu: {question}
SQL Sorgusu:"""

    raw_sql = ask_ollama(prompt)
    return clean_sql(raw_sql)


def fix_sql_query(question: str, schema: str, failed_sql: str, error_message: str) -> str:
    """
    🔄 KENDİ KENDİNİ DÜZELTME (SELF-CORRECTION):
    Eğer üretilen SQL sorgusu SQLite'ta hata verirse, hatayı ve şemayı modele geri gönderip düzeltmesini ister.
    """
    prompt = f"""Sen uzman bir SQLite veri analistisin.
Kullanıcının sorusu şuydu: "{question}"

Veritabanı tablo şemaları:
{schema}

Az önce yazdığın şu SQL sorgusu:
{failed_sql}

SQLite veritabanında çalıştırılırken şu hatayı verdi:
{error_message}

Lütfen tablo ve sütun isimlerini şemadan dikkatlice kontrol et ve bu hatayı düzelterek SADECE geçerli SQLite SELECT sorgusunu yaz. Açıklama yazma.
Düzeltilmiş SQL Sorgusu:"""

    raw_sql = ask_ollama(prompt)
    return clean_sql(raw_sql)


def run_sql_query(sql_query: str) -> tuple[list[str], list[tuple]]:
    """
    2. ADIM: Üretilen SQL sorgusunu güvenlik kontrolünden geçirir ve
    trentsepet.db üzerinde SALT OKUNUR (Read-Only) modda çalıştırır.
    """
    is_safe, safety_msg = validate_sql_safety(sql_query)
    if not is_safe:
        raise PermissionError(safety_msg)

    # SQLite'a Salt-Okunur (mode=ro) URI ile bağlanarak işletim sistemi seviyesinde de silmeyi engelliyoruz
    ro_uri = f"{DB_PATH.as_uri()}?mode=ro"
    with sqlite3.connect(ro_uri, uri=True) as conn:
        cursor = conn.cursor()
        cursor.execute(sql_query)
        rows = cursor.fetchall()
        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        return columns, rows


def execute_with_self_correction(
    question: str,
    schema: str,
    initial_sql: str | None = None,
    max_retries: int = 3,
) -> tuple[str, list[str], list[tuple], list[dict]]:
    """
    Soruyu SQL'e çevirip çalıştırır. Eğer SQLite hatası oluşursa max_retries (3) defaya kadar
    hatayı yapay zekaya geri besleyerek kendi kendini düzeltmesini (Self-Correction) sağlar.
    """
    sql_query = initial_sql if initial_sql is not None else question_to_sql(question, schema)
    attempts_log: list[dict] = []

    for attempt in range(1, max_retries + 1):
        try:
            columns, rows = run_sql_query(sql_query)
            return sql_query, columns, rows, attempts_log
        except PermissionError:
            # Güvenlik engeline takıldıysa tekrar deneme, doğrudan engelle!
            raise
        except Exception as e:
            error_msg = str(e)
            attempts_log.append(
                {
                    "attempt": attempt,
                    "failed_sql": sql_query,
                    "error": error_msg,
                }
            )
            if attempt < max_retries:
                sql_query = fix_sql_query(question, schema, sql_query, error_msg)
            else:
                raise RuntimeError(
                    f"{max_retries} deneme sonunda SQL hatası düzeltilemedi. Son hata: {error_msg}"
                ) from e

    return sql_query, [], [], attempts_log


def summarize_results(question: str, sql_query: str, columns: list[str], rows: list[tuple]) -> str:
    """3. ADIM: Veritabanından gelen rakamları yönetici için anlaşılır Türkçe cümleye çevirir."""
    formatted_rows = [dict(zip(columns, row)) for row in rows]
    prompt = f"""Sen TrentSepet e-ticaret şirketinin akıllı veri asistanısın.
Yönetici sana şu soruyu sordu: "{question}"

Veritabanında şu SQL sorgusu çalıştırıldı:
{sql_query}

Ve veritabanından şu sonuç döndü:
{json.dumps(formatted_rows, ensure_ascii=False)}

Lütfen bu veritabanı sonucunu yöneticiye kısa, net ve kibar bir Türkçe ile (1-2 cümlede) açıkla. Rakamları mutlaka belirt."""

    return ask_ollama(prompt)


def ask_assistant(question: str) -> None:
    """Tek bir soruyu uçtan uca (Soru -> SQL -> Kendi Kendini Düzeltme & Güvenlik -> Türkçe Cevap) işler."""
    schema = get_db_schema()

    print(f"\n❓ SORU: {question}")
    print("-" * 60)

    try:
        sql_query, columns, rows, attempts_log = execute_with_self_correction(question, schema)

        if attempts_log:
            print(f"🔄 Asistan {len(attempts_log)} hatalı denemeyi kendi kendine düzeltti!")
            for log in attempts_log:
                print(f"   [Deneme {log['attempt']} Hatası]: {log['error']} -> SQL: {log['failed_sql']}")

        print(f"🧠 1. Çalıştırılan Güvenli SQL Sorgusu:\n{sql_query}\n")
        print(f"📊 2. Veritabanından Gelen Ham Veri:")
        print(f"   Sütunlar: {columns}")
        print(f"   Kayıtlar: {rows}\n")
    except PermissionError as pe:
        print(f"🛡️ {pe}")
        return
    except Exception as e:
        print(f"❌ SQL Çalıştırma Hatası: {e}")
        return

    # 3. Adım: Sonucu Türkçe yorumla
    answer = summarize_results(question, sql_query, columns, rows)
    print(f"🤖 3. Asistanın Yorumu:\n{answer}")
    print("=" * 60)


if __name__ == "__main__":
    init_db()

    print("\n🛒 TrentSepet E-Ticaret Analitik Asistanı (Seviye 3 - Güvenli & Kendi Kendini Düzelten) Başlatıldı!")
    ornek_soru = "En çok hangi kategoriden ürün satıldı?"
    ask_assistant(ornek_soru)

    while True:
        kullanici_sorusu = input("\nSormak istediğiniz soru (Çıkmak için 'q' yazın): ").strip()
        if not kullanici_sorusu or kullanici_sorusu.lower() == "q":
            print("Görüşmek üzere!")
            break
        ask_assistant(kullanici_sorusu)
