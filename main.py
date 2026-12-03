import json
import re
import sqlite3
import urllib.request
from typing import Iterator
from database import DB_PATH, get_db_schema, init_db
from knowledge_base import retrieve_few_shot_examples, retrieve_relevant_chunks, semantic_route_intent

# Bilgisayarımızda yerel çalışan Ollama sunucu adresi ve indirdiğimiz modeller
OLLAMA_URL = "http://localhost:11434/api/generate"
AVAILABLE_MODELS = ["qwen2.5-coder:7b", "qwen2.5-coder:3b"]
MODEL_NAME = "qwen2.5-coder:7b"

# ⚡ Ollama Performans Ayarları:
# - OLLAMA_NUM_CTX: Bellek penceresini 2048 token ile sınırlar (işlemci/RAM yükünü ciddi azaltır)
# - OLLAMA_KEEP_ALIVE: Modeli 30 dakika boyunca RAM'de sıcak tutar (her soruda yeniden yüklemez)
OLLAMA_NUM_CTX = 2048
OLLAMA_KEEP_ALIVE = "30m"

# Türkçe yanıt kalitesini koruyan sistem talimatı (Rusça/Çince kelime sızmasını engeller)
TURKISH_SYSTEM_PROMPT = (
    "Sen yalnızca akıcı, sade ve kurallı Türkçe yazan bir e-ticaret veri asistanısın. "
    "Cevaplarında KESİNLİKLE Rusça, Çince, Kiril harfi veya yabancı dilde kelime "
    "(örneğin 'пункт', 'мадде' vb.) kullanma. Madde referansı verirken yalnızca Türkçe "
    "'madde' kelimesini kullan (örneğin: DOC-01, 2. madde)."
)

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


def ask_ollama(
    prompt: str,
    model_name: str | None = None,
    num_predict: int = 256,
) -> str:
    """Yerel çalışan Ollama modeline metin (prompt) gönderir ve cevabın tamamını tek seferde döndürür."""
    payload = {
        "model": model_name or MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {
            "temperature": 0.0,
            "num_ctx": OLLAMA_NUM_CTX,
            "num_predict": num_predict,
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


def ask_ollama_stream(
    prompt: str,
    model_name: str | None = None,
    num_predict: int = 384,
    system_prompt: str = TURKISH_SYSTEM_PROMPT,
) -> Iterator[str]:
    """
    ⚡ CANLI AKIŞ (TOKEN STREAMING):
    Ollama'ya 'stream: True' ve katı Türkçe sistem talimatı gönderir; model her bir
    kelime parçacığını (token) ürettiği anda canlı olarak (yield ile) ekrana akıtır.
    """
    payload = {
        "model": model_name or MODEL_NAME,
        "system": system_prompt,
        "prompt": prompt,
        "stream": True,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {
            "temperature": 0.15,
            "repeat_penalty": 1.08,
            "num_ctx": OLLAMA_NUM_CTX,
            "num_predict": num_predict,
        },
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL,
        data=data,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as response:
        for raw_line in response:
            line = raw_line.decode("utf-8").strip()
            if not line:
                continue
            chunk = json.loads(line)
            token = chunk.get("response", "")
            if token:
                yield token
            if chunk.get("done", False):
                break


def classify_intent(
    question: str,
    chat_history: list[dict] | None = None,
    model_name: str | None = None,
) -> str:
    """
    🧭 SEMANTİK YÖNLENDİRİCİ AJAN (SEMANTIC ROUTER + LLM FALLBACK):
    1. Aşama (Güvenlik & Kısa Sohbet): DELETE/DROP güvenlik testleri ve çok kısa selamlaşmalar anında yönlendirilir.
    2. Aşama (Semantik Router): `paraphrase-multilingual` vektörleriyle 4 rota arasında anlamsal Kosinüs Benzerliği
       hesaplanır; kelime ezberlemeden doğru rota milisaniyede seçilir.
    3. Aşama (LLM Fallback): Yalnızca vektör güven skoru düşük (belirsiz) sorularda konuşma geçmişiyle LLM'e danışır.
    """
    q_lower = question.lower().strip()

    # 1. Güvenlik testi sorularını doğrudan SQL aracına yönlendir
    if any(k in q_lower for k in ("delete ", "drop ", "truncate ", "tüm kayıtları", "siparişleri sil")):
        return "SQL_VERITABANI"

    # 2. Çok kısa günlük sohbet ve selamlaşmaları anında GENEL_SOHBET'e yönlendir
    sohbet_kaliplari = (
        "merhaba", "selam", "selamlar", "nasılsın", "nasilsin", "naber", "ne haber",
        "günaydın", "gunaydin", "iyi günler", "iyi akşamlar", "teşekkür", "tesekkur",
        "sağ ol", "sag ol", "eyvallah", "kolay gelsin", "kimsin", "sen kimsin", "adın ne",
    )
    kelimeler = re.findall(r"[a-zçğıöşü0-9]+", q_lower)
    if len(kelimeler) <= 4 and any(k in q_lower for k in sohbet_kaliplari):
        return "GENEL_SOHBET"

    # 3. Semantik Router (Vektör Tabanlı Anlamsal Yönlendirme)
    sem_route, _ = semantic_route_intent(question, min_confidence=0.42)
    if sem_route is not None:
        return sem_route

    # 4. Belirsiz sorularda LLM Yönlendirici (Sadece 16 token üretim sınırıyla hızlı fallback)
    history_text = format_chat_history(chat_history, max_turns=2)
    prompt = f"""Sen TrentSepet yapay zeka sisteminin Yönlendirici Ajanısın (Router Agent).
Görevin, kullanıcının sorusunu inceleyip aşağıdaki 4 araçtan (kategoriden) SADECE BİRİNİN adını döndürmektir:

1. HIBRIT_SQL_RAG (Hem şirket kuralı/barajı/cezasını okuyup HEM de veritabanından o kurala uyan mağaza/kargo/siparişleri bulmak gerekiyorsa)
2. SQL_VERITABANI (Sadece veritabanından sayısal analiz, listeleme veya önceki SQL sorusunun devamı)
3. BILGI_BANKASI_RAG (Sadece şirket politikaları, iade süresi, kargo cezası, satıcı puan barajı, hak ediş kuralları)
4. GENEL_SOHBET (Selamlaşma, hal hatır, teşekkür veya genel sohbet)

Önceki Konuşma:
{history_text}

Kullanıcının Mesajı: "{question}"

Lütfen SADECE kategori adını (HIBRIT_SQL_RAG veya SQL_VERITABANI veya BILGI_BANKASI_RAG veya GENEL_SOHBET) tek kelime olarak yaz:"""

    raw_intent = ask_ollama(prompt, model_name=model_name, num_predict=16).upper()
    if "HIBRIT" in raw_intent:
        return "HIBRIT_SQL_RAG"
    if "BILGI_BANKASI_RAG" in raw_intent or "RAG" in raw_intent:
        return "BILGI_BANKASI_RAG"
    if "GENEL_SOHBET" in raw_intent or "SOHBET" in raw_intent:
        return "GENEL_SOHBET"
    return "SQL_VERITABANI"


def answer_with_rag_stream(
    question: str,
    retrieved_chunks: list[dict],
    chat_history: list[dict] | None = None,
    model_name: str | None = None,
) -> Iterator[str]:
    """
    📚 RAG YANIT ÜRETİCİ:
    Şirket Bilgi Bankasından bulunan doküman parçalarını (chunks) bağlam olarak LLM'e verir
    ve sadece bu resmi kurallara dayanarak canlı akışla (streaming) yanıt üretir.
    """
    context_blocks = []
    for c in retrieved_chunks:
        context_blocks.append(f"[{c['id']} - {c['title']}]\n{c['content']}")
    context_text = "\n\n".join(context_blocks)
    history_text = format_chat_history(chat_history, max_turns=2)

    prompt = f"""Sen TrentSepet e-ticaret şirketinin resmi Bilgi Bankası (RAG) asistanısın.
Aşağıda şirketin resmi politika ve kural dokümanlarından bulunan ilgili bölümler verilmiştir:

--- ŞİRKET BİLGİ BANKASI DOKÜMANLARI ---
{context_text}
----------------------------------------

Önceki Konuşma:
{history_text}

Kullanıcının Sorusu: "{question}"

Kurallar:
1. Kullanıcının sorusunu YALNIZCA yukarıdaki Şirket Bilgi Bankası dokümanlarındaki bilgilere dayanarak yanıtla.
2. Dokümanlarda geçen gün sayılarını, yüzdeleri ve kuralları net ve maddeli bir Türkçe ile açıkla.
3. Hangi dokümandan (`DOC-01`, `DOC-02` vb.) yararlandığını cevabın içinde parantez içinde belirt.

Cevap:"""

    return ask_ollama_stream(prompt, model_name=model_name)


def answer_general_chat_stream(
    question: str,
    chat_history: list[dict] | None = None,
    model_name: str | None = None,
) -> Iterator[str]:
    """
    💬 GENEL SOHBET YANIT ÜRETİCİ:
    Selamlaşma, hal hatır sorma, teşekkür ve genel sohbet mesajlarına robotik listeler yapmadan,
    %100 doğal, samimi ve düzgün bir Türkçe ile canlı akış (streaming) yanıtı üretir.
    """
    import time

    q_lower = question.lower().strip()

    # Sık kullanılan günlük sohbet ifadeleri için %100 doğal ve kusursuz Türkçe yanıtlar
    hazir_yanit = None
    if any(k in q_lower for k in ("nasılsın", "nasilsin", "naber", "ne haber", "keyifler nasıl")):
        hazir_yanit = (
            "Teşekkür ederim, gayet iyiyim! Siz nasılsınız? "
            "Bugün TrentSepet verilerinde veya şirket politikalarında birlikte neyi inceleyelim?"
        )
    elif any(k in q_lower for k in ("teşekkür", "tesekkur", "sağ ol", "sag ol", "eyvallah", "harikasın", "süpersin")):
        hazir_yanit = (
            "Rica ederim, ne demek! Yardımcı olabildiysem ne mutlu bana. "
            "Başka merak ettiğiniz bir veri veya analiz olursa her zaman buradayım."
        )
    elif any(k in q_lower for k in ("günaydın", "gunaydin", "iyi günler", "iyi akşamlar", "kolay gelsin")):
        hazir_yanit = (
            "Çok teşekkürler, size de iyi çalışmalar ve harika bir gün dilerim! "
            "İncelemek istediğiniz bir satış raporu veya pazaryeri verisi var mı?"
        )
    elif any(k in q_lower for k in ("merhaba", "selam", "selamlar", "hey")) and len(q_lower.split()) <= 3:
        hazir_yanit = (
            "Merhaba! Hoş geldiniz. Bugün TrentSepet pazaryeri verilerinde hangi konuyu incelemek istersiniz?"
        )

    if hazir_yanit is not None:
        for kelime in hazir_yanit.split(" "):
            yield kelime + " "
            time.sleep(0.03)
        return

    history_text = format_chat_history(chat_history, max_turns=2)
    prompt = f"""Sen TrentSepet e-ticaret şirketinde çalışan akıllı, samimi ve doğal konuşan bir veri asistanısın.

Önceki Konuşma:
{history_text}

Kullanıcının Mesajı: "{question}"

Çok Önemli Kurallar:
1. Tıpkı gerçek ve kibar bir insan iş arkadaşı gibi SADECE 1-2 cümlelik doğal, sıcak bir Türkçe ile cevap ver.
2. ASLA maddeli veya numaralı liste (1., 2. veya •) yapma!
3. Bozuk veya devrik çeviri cümleleri kurma; sade, akıcı ve düzgün bir Türkçe kullan.

Doğal Yanıt:"""

    for token in ask_ollama_stream(prompt, model_name=model_name, num_predict=160):
        yield token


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
    """
    cleaned = sql_query.strip()
    if not cleaned:
        return False, "Üretilen SQL sorgusu boş."

    statements = [s.strip() for s in cleaned.split(";") if s.strip()]
    if len(statements) > 1:
        return False, "Güvenlik nedeniyle tek seferde birden fazla SQL komutu çalıştırılamaz."

    words = re.findall(r"\b[A-Za-z_]+\b", cleaned.upper())
    if not words or words[0] not in {"SELECT", "WITH"}:
        return False, "Güvenlik Engeli: Asistan yalnızca veri okuma (SELECT) sorguları çalıştırabilir!"

    for word in words:
        if word in FORBIDDEN_SQL_KEYWORDS:
            return False, f"Güvenlik Engeli: `{word}` komutu veritabanı güvenliği için yasaklanmıştır!"

    return True, "Güvenli"


def format_chat_history(chat_history: list[dict] | None, max_turns: int = 3) -> str:
    """
    🗂️ KONUŞMA HAFIZASI (CONVERSATIONAL MEMORY):
    Son `max_turns` (3) konuşmadaki kullanıcı sorusunu, üretilen SQL'i ve kısa cevabı metin haline getirir.
    Sistemin ilk otomatik karşılama mesajını ("Merhaba! Ben TrentSepet...") hafızaya dahil etmez.
    """
    if not chat_history:
        return "Önceki konuşma yok (Bu ilk soru)."

    # İlk otomatik karşılama mesajını filtrele ki model o şablonu taklit etmesin
    filtered_history = [
        m for m in chat_history
        if not (
            m.get("role") == "assistant"
            and (m.get("welcome") or "Çok Araçlı (Multi-Tool) Yapay Zeka Ajanı" in m.get("content", ""))
        )
    ]

    turns = []
    recent_messages = filtered_history[-(max_turns * 2) :]
    for msg in recent_messages:
        role = msg.get("role", "")
        content = msg.get("content", "")
        if role == "user":
            turns.append(f"- Kullanıcı Sorusu: {content}")
        elif role == "assistant":
            sql = msg.get("sql", "")
            if sql:
                turns.append(f"  Üretilen SQL: {sql}")
            if content:
                turns.append(f"  Asistan Özeti: {content[:200]}")

    return "\n".join(turns) if turns else "Önceki konuşma yok."


def format_few_shot_examples(examples: list[dict]) -> str:
    """Seçilen altın standart SQL örneklerini (Few-Shot) prompt için metne dönüştürür."""
    if not examples:
        return ""
    blocks = []
    for ex in examples:
        blocks.append(
            f"Örnek ({ex['id']} - {ex['topic']}):\n"
            f"Soru: {ex['question']}\n"
            f"SQL:\n{ex['sql']}"
        )
    return "\n\n".join(blocks)


def question_to_sql(
    question: str,
    schema: str,
    chat_history: list[dict] | None = None,
    few_shot_examples: list[dict] | None = None,
    model_name: str | None = None,
    rag_context: list[dict] | None = None,
) -> str:
    """1. ADIM: Kullanıcının Türkçe sorusunu, konuşma hafızasını, Few-Shot örneklerini ve varsa RAG şirket kurallarını kullanarak SQL'e çevirir."""
    history_text = format_chat_history(chat_history)
    if few_shot_examples is None:
        few_shot_examples = retrieve_few_shot_examples(question, top_k=2)
    few_shot_text = format_few_shot_examples(few_shot_examples)

    rag_block = ""
    if rag_context:
        rag_lines = [f"[{c['id']} - {c['title']}]\n{c['content']}" for c in rag_context]
        rag_block = (
            "\n--- ŞİRKET KURALLARI BAĞLAMI (RAG) ---\n"
            "ÖNEMLİ: Aşağıdaki şirket dokümanlarındaki sayısal eşikleri (örneğin Yıldız Satıcı >= 9.5, "
            "uyarı < 8.0, kısıtlama < 7.0, gecikme > 0) okuyup SQL sorgusunun WHERE şartında kullan!\n"
            + "\n\n".join(rag_lines)
            + "\n--------------------------------------\n"
        )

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
{rag_block}
--- BENZER ALTIN SQL ÖRNEKLERİ (FEW-SHOT REFERANSLARI) ---
{few_shot_text}
----------------------------------------------------------

Önceki Konuşma Geçmişi (Eğer kullanıcının yeni sorusu "onun", "bu satıcının", "peki İstanbul için", "aynı listeyi..." gibi önceki soruya atıfta bulunuyorsa bu geçmişteki SQL ve cevabı referans al):
{history_text}

Kullanıcının Yeni Sorusu: {question}
SQL Sorgusu:"""

    raw_sql = ask_ollama(prompt, model_name=model_name)
    return clean_sql(raw_sql)


def _tr_lower(text: str | None) -> str | None:
    """SQLite LOWER() fonksiyonunu Türkçe İ/I/ı/i harfleriyle %100 uyumlu hale getirir."""
    if text is None:
        return None
    return str(text).replace("İ", "i").replace("I", "ı").lower()


def get_sample_values_hint() -> str:
    """Boş sonuç dönen sorguları düzeltirken modele veritabanındaki gerçek kategori/kargo/iade/şehir örneklerini verir."""
    try:
        ro_uri = f"{DB_PATH.as_uri()}?mode=ro"
        with sqlite3.connect(ro_uri, uri=True) as conn:
            c = conn.cursor()
            kategoriler = [r[0] for r in c.execute("SELECT DISTINCT kategori_adi FROM kategoriler LIMIT 12;")]
            kargolar = [r[0] for r in c.execute("SELECT DISTINCT kargo_firmasi FROM kargolar LIMIT 10;")]
            iadeler = [r[0] for r in c.execute("SELECT DISTINCT iade_nedeni FROM iadeler LIMIT 10;")]
            iade_durumlari = [r[0] for r in c.execute("SELECT DISTINCT iade_durumu FROM iadeler LIMIT 5;")]
            sehirler = [r[0] for r in c.execute("SELECT DISTINCT sehir FROM musteriler LIMIT 12;")]
        return (
            f"- kategoriler.kategori_adi: {kategoriler}\n"
            f"- kargolar.kargo_firmasi: {kargolar}\n"
            f"- iadeler.iade_nedeni: {iadeler}\n"
            f"- iadeler.iade_durumu: {iade_durumlari}\n"
            f"- sehir örnekleri: {sehirler}"
        )
    except Exception:
        return ""


def fix_sql_query(
    question: str,
    schema: str,
    failed_sql: str,
    error_message: str,
    model_name: str | None = None,
    chat_history: list[dict] | None = None,
    rag_context: list[dict] | None = None,
    sample_values_hint: str = "",
) -> str:
    """
    🔄 BAĞLAM KORUMALI KENDİ KENDİNİ DÜZELTME (CONTEXT-AWARE SELF-CORRECTION):
    SQLite hatası veya beklenmedik boş sonuç (0 kayıt) durumunda; şema, konuşma hafızası,
    RAG şirket kuralları ve gerçek değer örnekleriyle birlikte sorguyu modele düzelttirir.
    """
    history_text = format_chat_history(chat_history)
    rag_block = ""
    if rag_context:
        rag_lines = [f"[{c['id']} - {c['title']}]\n{c['content']}" for c in rag_context]
        rag_block = "\n--- ŞİRKET KURALLARI BAĞLAMI (RAG) ---\n" + "\n\n".join(rag_lines) + "\n"

    hint_block = ""
    if sample_values_hint:
        hint_block = f"\n--- VERİTABANINDAKİ GERÇEK DEĞER ÖRNEKLERİ ---\n{sample_values_hint}\n"

    prompt = f"""Sen uzman bir SQLite veri analistisin.
Kullanıcının sorusu şuydu: "{question}"

Veritabanı tablo şemaları:
{schema}
{rag_block}{hint_block}
Önceki Konuşma Geçmişi:
{history_text}

Az önce yazdığın şu SQL sorgusu:
{failed_sql}

Şu sorunla karşılaştı:
{error_message}

Kurallar:
1. Tablo ve sütun isimlerini şemadan dikkatlice kontrol et.
2. Metin karşılaştırmalarında Türkçe büyük/küçük harf farkı için `LOWER(sutun) = LOWER('deger')` veya `LIKE` kullan.
3. SADECE düzeltilmiş geçerli SQLite SELECT sorgusunu yaz. Açıklama yazma.
Düzeltilmiş SQL Sorgusu:"""

    raw_sql = ask_ollama(prompt, model_name=model_name)
    return clean_sql(raw_sql)


def run_sql_query(sql_query: str) -> tuple[list[str], list[tuple]]:
    """
    2. ADIM: Üretilen SQL sorgusunu güvenlik kontrolünden geçirir ve
    trentsepet.db üzerinde SALT OKUNUR (Read-Only) + Türkçe uyumlu LOWER() ile çalıştırır.
    """
    is_safe, safety_msg = validate_sql_safety(sql_query)
    if not is_safe:
        raise PermissionError(safety_msg)

    ro_uri = f"{DB_PATH.as_uri()}?mode=ro"
    with sqlite3.connect(ro_uri, uri=True) as conn:
        # SQLite'ın dahili LOWER() fonksiyonunu Türkçe İ/I/ı/i uyumlu hale getir
        conn.create_function("LOWER", 1, _tr_lower)
        conn.create_function("TR_LOWER", 1, _tr_lower)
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
    chat_history: list[dict] | None = None,
    model_name: str | None = None,
    rag_context: list[dict] | None = None,
) -> tuple[str, list[str], list[tuple], list[dict]]:
    """
    Soruyu SQL'e çevirip çalıştırır:
    - SQLite hatası oluşursa max_retries (3) defaya kadar bağlamı koruyarak düzeltir.
    - Sorgu WHERE filtresi içeriyor ve 0 kayıt (boş sonuç) döndürüyorsa, Türkçe karakter veya
      yanlış metin değeri ihtimaline karşı 1 kez gerçek değer örnekleriyle otomatik düzeltme dener.
    """
    sql_query = (
        initial_sql
        if initial_sql is not None
        else question_to_sql(
            question,
            schema,
            chat_history=chat_history,
            model_name=model_name,
            rag_context=rag_context,
        )
    )
    attempts_log: list[dict] = []
    empty_retry_done = False

    for attempt in range(1, max_retries + 1):
        try:
            columns, rows = run_sql_query(sql_query)

            # Boş sonuç koruması: WHERE içeren sorgu 0 kayıt döndürdüyse 1 kez gerçek değerlerle düzeltmeyi dene
            if not rows and "WHERE" in sql_query.upper() and not empty_retry_done and attempt < max_retries:
                empty_retry_done = True
                empty_msg = (
                    "Sorgu hata vermedi ama 0 kayıt (boş sonuç) döndürdü. "
                    "Türkçe karakter (İ/ı/ş/ğ/ü/ö/ç) veya veritabanındaki gerçek metin değerlerini kontrol et."
                )
                attempts_log.append(
                    {
                        "attempt": attempt,
                        "failed_sql": sql_query,
                        "error": empty_msg,
                    }
                )
                sql_query = fix_sql_query(
                    question,
                    schema,
                    sql_query,
                    empty_msg,
                    model_name=model_name,
                    chat_history=chat_history,
                    rag_context=rag_context,
                    sample_values_hint=get_sample_values_hint(),
                )
                continue

            return sql_query, columns, rows, attempts_log
        except PermissionError:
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
                sql_query = fix_sql_query(
                    question,
                    schema,
                    sql_query,
                    error_msg,
                    model_name=model_name,
                    chat_history=chat_history,
                    rag_context=rag_context,
                )
            else:
                raise RuntimeError(
                    f"{max_retries} deneme sonunda SQL hatası düzeltilemedi. Son hata: {error_msg}"
                ) from e

    return sql_query, [], [], attempts_log


def build_summary_prompt(question: str, sql_query: str, columns: list[str], rows: list[tuple]) -> str:
    """Sonuçları Türkçe özetlemek için kullanılan prompt'u hazırlar."""
    formatted_rows = [dict(zip(columns, row)) for row in rows]
    return f"""Sen TrentSepet e-ticaret şirketinin akıllı veri asistanısın.
Yönetici sana şu soruyu sordu: "{question}"

Veritabanında şu SQL sorgusu çalıştırıldı:
{sql_query}

Ve veritabanından şu sonuç döndü:
{json.dumps(formatted_rows, ensure_ascii=False)}

Lütfen bu veritabanı sonucunu yöneticiye kısa, net ve kibar bir Türkçe ile (1-2 cümlede) açıkla. Rakamları mutlaka belirt."""


def summarize_results(
    question: str,
    sql_query: str,
    columns: list[str],
    rows: list[tuple],
    model_name: str | None = None,
) -> str:
    """3. ADIM (Normal): Veritabanından gelen rakamları tek seferde Türkçe cümleye çevirir."""
    prompt = build_summary_prompt(question, sql_query, columns, rows)
    return ask_ollama(prompt, model_name=model_name, num_predict=220)


def summarize_results_stream(
    question: str,
    sql_query: str,
    columns: list[str],
    rows: list[tuple],
    model_name: str | None = None,
) -> Iterator[str]:
    """3. ADIM (Canlı Akış / Streaming): Türkçe açıklamayı kelime kelime (token token) canlı akıtır."""
    prompt = build_summary_prompt(question, sql_query, columns, rows)
    return ask_ollama_stream(prompt, model_name=model_name, num_predict=220)


def synthesize_hybrid_stream(
    question: str,
    retrieved_chunks: list[dict],
    sql_query: str,
    columns: list[str],
    rows: list[tuple],
    model_name: str | None = None,
) -> Iterator[str]:
    """
    🤝 ÇOK ADIMLI HİBRİT AJAN SENTEZİ (RAG + SQL):
    1. adımda Şirket Bilgi Bankasından (RAG) bulunan resmi kurallar ile
    2. adımda SQLite veritabanından çekilen gerçek rakamları birleştirerek
    yönetici için aksiyon odaklı, doküman referanslı (DOC-XX) Türkçe rapor üretir.
    """
    context_blocks = [f"[{c['id']} - {c['title']}]\n{c['content']}" for c in retrieved_chunks]
    rag_text = "\n\n".join(context_blocks)
    formatted_rows = [dict(zip(columns, row)) for row in rows[:20]]

    prompt = f"""Sen TrentSepet e-ticaret şirketinin Çok Adımlı Hibrit (SQL + RAG) Yapay Zeka Ajanısın.
Yönetici sana şu soruyu sordu: "{question}"

--- ADIM 1: ŞİRKET BİLGİ BANKASI KURALLARI (RAG) ---
{rag_text}
----------------------------------------------------

--- ADIM 2: VERİTABANINDAN ÇEKİLEN GERÇEK VERİLER (SQL) ---
Çalıştırılan SQL:
{sql_query}

Sonuç Kayıtları:
{json.dumps(formatted_rows, ensure_ascii=False)}
-----------------------------------------------------------

Görevin:
1. Yukarıdaki GERÇEK VERİTABANI SONUÇLARINI (mağaza/kargo isimleri ve rakamları) ve RESMİ ŞİRKET KURALLARINI (DOC-01, DOC-02, DOC-03 vb.) birleştirerek yöneticiye net bir **Aksiyon Raporu** yaz.
2. Her mağaza/kargo veya bulgunun hangi resmi kurala (`DOC-03`, `DOC-02` vb.) göre hangi yaptırım, ceza veya ödüle tabi olduğunu açıkça ve maddeli bir Türkçe ile belirt.
3. Sadece yukarıdaki verilere ve dokümanlara dayan, kesinlikle dışarıdan bilgi uydurma.

Yönetici Aksiyon Raporu:"""

    return ask_ollama_stream(prompt, model_name=model_name, num_predict=450)


# Yapısal Çıktı (Structured Output) için JSON Schema tanımı
REVIEW_ANALYSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "genel_duygu": {
            "type": "string",
            "enum": ["Olumlu", "Karışık", "Olumsuz"],
        },
        "memnuniyet_skoru": {
            "type": "integer",
            "minimum": 0,
            "maximum": 100,
        },
        "ozet": {"type": "string"},
        "olumlu_yonler": {
            "type": "array",
            "items": {"type": "string"},
        },
        "sikayet_konulari": {
            "type": "array",
            "items": {"type": "string"},
        },
        "oncelikli_aksiyon": {"type": "string"},
    },
    "required": [
        "genel_duygu",
        "memnuniyet_skoru",
        "ozet",
        "olumlu_yonler",
        "sikayet_konulari",
        "oncelikli_aksiyon",
    ],
}


def ask_ollama_json(
    prompt: str,
    json_schema: dict,
    model_name: str | None = None,
    num_predict: int = 420,
) -> dict:
    """
    YAPISAL ÇIKTI (STRUCTURED OUTPUT / JSON SCHEMA):
    Ollama'nın `format` parametresine doğrudan JSON Schema vererek modelin yalnızca
    bu şemaya %100 uyan geçerli bir JSON nesnesi üretmesini garanti altına alır.
    """
    payload = {
        "model": model_name or MODEL_NAME,
        "system": TURKISH_SYSTEM_PROMPT,
        "prompt": prompt,
        "format": json_schema,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {
            "temperature": 0.1,
            "repeat_penalty": 1.08,
            "num_ctx": OLLAMA_NUM_CTX,
            "num_predict": num_predict,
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
        raw_text = result.get("response", "").strip()
        return json.loads(raw_text)


def analyze_reviews_json(
    entity_name: str,
    reviews: list[tuple],
    model_name: str | None = None,
) -> dict:
    """
    Seçilen ürün veya satıcının müşteri yorumlarını Structured Output (JSON Schema)
    kullanarak duygu, memnuniyet skoru, olumlu yönler, şikayet konuları ve acil aksiyona ayırır.
    """
    if not reviews:
        return {
            "genel_duygu": "Karışık",
            "memnuniyet_skoru": 0,
            "ozet": "Bu seçim için henüz müşteri yorumu bulunmuyor.",
            "olumlu_yonler": [],
            "sikayet_konulari": [],
            "oncelikli_aksiyon": "Müşteri yorumu toplamak için teslimat sonrası değerlendirme hatırlatması gönderin.",
        }

    # Düşük ve yüksek puanlı yorumları dengeli örnekleyerek (en fazla 25 yorum) LLM'e ver
    low_reviews = [r for r in reviews if r[0] <= 3][:12]
    high_reviews = [r for r in reviews if r[0] >= 4][:13]
    sampled = low_reviews + high_reviews
    if not sampled:
        sampled = reviews[:25]

    ort_puan = sum(r[0] for r in reviews) / len(reviews)
    yorum_satirlari = [f"- ({puan}/5 yıldız, {tarih}): {metin}" for puan, metin, tarih in sampled]
    yorum_metni = "\n".join(yorum_satirlari)

    prompt = f"""Aşağıda TrentSepet pazaryerindeki '{entity_name}' için gerçek müşteri yorumları verilmiştir.
Toplam yorum sayısı: {len(reviews)} | Ortalama yıldız puanı: {ort_puan:.2f} / 5

Müşteri Yorumları (Örneklem):
{yorum_metni}

Görevin:
Yukarıdaki yorumları analiz edip istenen JSON şemasını eksiksiz ve sade Türkçe ile doldur:
- genel_duygu: 'Olumlu', 'Karışık' veya 'Olumsuz'
- memnuniyet_skoru: 0 ile 100 arasında tam sayı
- ozet: Yönetici için 1-2 cümlelik net Türkçe özet
- olumlu_yonler: En fazla 3 kısa madde (yorumlarda övülen yönler)
- sikayet_konulari: En fazla 3 kısa madde (yorumlarda şikayet edilen kök nedenler)
- oncelikli_aksiyon: Yöneticinin hemen atması gereken en önemli 1 somut aksiyon"""

    parsed = ask_ollama_json(prompt, REVIEW_ANALYSIS_SCHEMA, model_name=model_name)
    # Savunmacı doğrulama
    parsed["memnuniyet_skoru"] = max(0, min(100, int(parsed.get("memnuniyet_skoru", round(ort_puan * 20)))))
    return parsed


def ask_assistant(question: str, chat_history: list[dict] | None = None) -> dict | None:
    """Tek bir soruyu uçtan uca (Router Ajan -> SQL veya RAG veya Sohbet -> Canlı Cevap) işler."""
    print(f"\n❓ SORU: {question}")
    print("-" * 60)

    intent = classify_intent(question, chat_history=chat_history)
    print(f"🔀 Yönlendirici Ajan (Router) Kararı: {intent}\n")

    if intent == "BILGI_BANKASI_RAG":
        chunks = retrieve_relevant_chunks(question, top_k=2)
        print(f"📚 RAG Bulunan Dokümanlar: {[c['id'] + ' ' + c['title'] for c in chunks]}\n")
        print("🤖 Asistanın Yanıtı: ", end="", flush=True)
        parts = []
        for token in answer_with_rag_stream(question, chunks, chat_history=chat_history):
            print(token, end="", flush=True)
            parts.append(token)
        print("\n" + "=" * 60)
        return {"intent": intent, "answer": "".join(parts).strip(), "sql": ""}

    if intent == "GENEL_SOHBET":
        print("🤖 Asistanın Yanıtı: ", end="", flush=True)
        parts = []
        for token in answer_general_chat_stream(question, chat_history=chat_history):
            print(token, end="", flush=True)
            parts.append(token)
        print("\n" + "=" * 60)
        return {"intent": intent, "answer": "".join(parts).strip(), "sql": ""}

    # Varsayılan: SQL_VERITABANI
    schema = get_db_schema()
    try:
        sql_query, columns, rows, attempts_log = execute_with_self_correction(
            question, schema, chat_history=chat_history
        )

        if attempts_log:
            print(f"🔄 Asistan {len(attempts_log)} hatalı denemeyi kendi kendine düzeltti!")
            for log in attempts_log:
                print(f"   [Deneme {log['attempt']} Hatası]: {log['error']} -> SQL: {log['failed_sql']}")

        print(f"🧠 1. Çalıştırılan Güvenli SQL Sorgusu:\n{sql_query}\n")
        print(f"📊 2. Veritabanından Gelen Ham Veri:")
        print(f"   Sütunlar: {columns}")
        print(f"   Kayıtlar (İlk 10): {rows[:10]}\n")
    except PermissionError as pe:
        print(f"🛡️ {pe}")
        return None
    except Exception as e:
        print(f"❌ SQL Çalıştırma Hatası: {e}")
        return None

    print("🤖 3. Asistanın Yorumu: ", end="", flush=True)
    full_answer_parts = []
    for token in summarize_results_stream(question, sql_query, columns, rows[:25]):
        print(token, end="", flush=True)
        full_answer_parts.append(token)
    print("\n" + "=" * 60)

    return {
        "intent": intent,
        "sql": sql_query,
        "answer": "".join(full_answer_parts).strip(),
    }


if __name__ == "__main__":
    init_db()

    print("\n🛒 TrentSepet Analitik Asistanı (Router Ajan + RAG + SQL + Hafıza) Başlatıldı!")
    cli_history: list[dict] = []

    while True:
        kullanici_sorusu = input("\nSormak istediğiniz soru (Çıkmak için 'q' yazın): ").strip()
        if not kullanici_sorusu or kullanici_sorusu.lower() == "q":
            print("Görüşmek üzere!")
            break
        res = ask_assistant(kullanici_sorusu, chat_history=cli_history)
        if res:
            cli_history.append({"role": "user", "content": kullanici_sorusu})
            cli_history.append({"role": "assistant", "content": res["answer"], "sql": res.get("sql", "")})
