import json
import re
import sqlite3
import urllib.request
from database import DB_PATH, get_db_schema, init_db

# Bilgisayarımızda yerel çalışan Ollama sunucu adresi ve indirdiğimiz model
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5-coder:3b"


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


def question_to_sql(question: str, schema: str) -> str:
    """1. ADIM: Kullanıcının Türkçe sorusunu veritabanı şemasına bakarak SQL sorgusuna çevirir."""
    prompt = f"""Sen uzman bir SQLite veri analistisin.
Aşağıda bir e-ticaret veritabanının tablo şemaları verilmiştir:

{schema}

Tablolar Arası İlişkiler ve Önemli Kurallar:
1. Kullanıcının sorusunu yanıtlamak için SADECE geçerli bir SQLite sorgusu yaz. Açıklama yazma.
2. Satışlar `siparisler` tablosunda tutulur (`urunler` tablosu sadece ürün kataloğudur).
3. "En çok satılan kategori" veya "En çok satılan ürün" gibi satış miktarı sorularında MUTLAKA `siparisler` tablosunu kullan ve satılan toplam adedi `SUM(siparisler.adet)` ile hesapla.
   - Kategori satışları için: `siparisler` -> `urunler` (`siparisler.urun_id = urunler.id`) -> `kategoriler` (`urunler.kategori_id = kategoriler.id`) tablolarını JOIN yap ve `SUM(siparisler.adet)` değerine göre sırala.
4. "En çok ciro / gelir / harcama" sorulursa `siparisler` tablosundaki `SUM(siparisler.toplam_tutar)` değerini hesapla.

Kullanıcının Sorusu: {question}
SQL Sorgusu:"""

    raw_sql = ask_ollama(prompt)
    return clean_sql(raw_sql)


def run_sql_query(sql_query: str) -> tuple[list[str], list[tuple]]:
    """2. ADIM: Üretilen SQL sorgusunu trentsepet.db üzerinde çalıştırır ve sonuçları getirir."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(sql_query)
        rows = cursor.fetchall()
        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        return columns, rows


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
    """Tek bir soruyu uçtan uca (Soru -> SQL -> Veritabanı -> Türkçe Cevap) işler."""
    schema = get_db_schema()

    print(f"\n❓ SORU: {question}")
    print("-" * 60)

    # 1. Adım: Soruyu SQL'e çevir
    sql_query = question_to_sql(question, schema)
    print(f"🧠 1. Üretilen SQL Sorgusu:\n{sql_query}\n")

    # 2. Adım: SQL'i veritabanında çalıştır
    try:
        columns, rows = run_sql_query(sql_query)
        print(f"📊 2. Veritabanından Gelen Ham Veri:")
        print(f"   Sütunlar: {columns}")
        print(f"   Kayıtlar: {rows}\n")
    except Exception as e:
        print(f"❌ SQL Çalıştırma Hatası: {e}")
        return

    # 3. Adım: Sonucu Türkçe yorumla
    answer = summarize_results(question, sql_query, columns, rows)
    print(f"🤖 3. Asistanın Yorumu:\n{answer}")
    print("=" * 60)


if __name__ == "__main__":
    # Veritabanı yoksa otomatik oluştur
    init_db()

    print("\n🛒 TrentSepet E-Ticaret Analitik Asistanı (Seviye 1) Başlatıldı!")
    print("Örnek soru test ediliyor...\n")

    # İlk örnek soruyu otomatik test edelim (Görseldeki Seviye 1 sorusu!)
    ornek_soru = "En çok hangi kategoriden ürün satıldı?"
    ask_assistant(ornek_soru)

    # Ardından kullanıcının kendi sorularını sorabileceği döngü
    while True:
        kullanici_sorusu = input("\nSormak istediğiniz soru (Çıkmak için 'q' yazın): ").strip()
        if not kullanici_sorusu or kullanici_sorusu.lower() == "q":
            print("Görüşmek üzere!")
            break
        ask_assistant(kullanici_sorusu)
