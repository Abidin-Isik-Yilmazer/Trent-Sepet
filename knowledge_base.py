import hashlib
import json
import math
import re
import urllib.request
from pathlib import Path

OLLAMA_EMBED_URL = "http://localhost:11434/api/embed"
EMBED_MODEL = "paraphrase-multilingual"
VECTOR_CACHE_PATH = Path(__file__).parent / "vector_cache.json"

# RAM içi vektör önbelleği (disk okumasını da hızlandırmak için)
_MEMORY_VECTOR_CACHE: dict[str, list[float]] | None = None

# TrentSepet Şirket Bilgi Bankası Doküman Parçaları (RAG Chunks)
KNOWLEDGE_BASE_CHUNKS = [
    {
        "id": "DOC-01",
        "title": "TrentSepet İade ve Değişim Politikası",
        "keywords": [
            "iade", "değişim", "cayma", "süre", "kaç gün", "koşul", "politika",
            "kozmetik", "hijyen", "kırık", "hasarlı", "kusurlu", "tutanak", "onay",
        ],
        "content": (
            "1. Cayma Hakkı ve İade Süresi: Müşteriler, ürünü teslim aldıkları tarihten itibaren 14 gün içinde "
            "herhangi bir gerekçe göstermeksizin ücretsiz iade talebi oluşturabilir.\n"
            "2. İade İstisnaları: 'Kozmetik & Kişisel Bakım' ile 'Süpermarket & Gıda' kategorilerindeki ürünlerde "
            "hijyen kuralları gereği ambalajı açılmış ürünlerin cayma hakkı kapsamında iadesi kabul edilmez (ancak kargoda "
            "hasarlı veya kusurlu ulaştıysa iade alınır).\n"
            "3. İade Onay Süreci: Satıcı mağaza, kendisine ulaşan iade paketi için en geç 3 iş günü içinde 'Onaylandı' "
            "veya 'İncelemede' kararı vermelidir. 3 iş günü içinde işlem yapılmazsa sistem iadeyi otomatik onaylar."
        ),
    },
    {
        "id": "DOC-02",
        "title": "Kargo SLA Kuralları ve Lojistik Gecikme Cezaları",
        "keywords": [
            "kargo", "lojistik", "gecikme", "ceza", "sla", "teslimat", "süresi",
            "trendexpress", "hızlıjet", "araslojistik", "yurtkargo", "mng", "fatura",
        ],
        "content": (
            "1. Standart Teslimat Taahhüdü (SLA): Anlaşmalı kargo firmaları (TrendExpress, YurtKargo, ArasLojistik, "
            "HızlıJet Kargo, MNG Ekspres) siparişleri 2 ile 4 iş günü içinde teslim etmekle yükümlüdür.\n"
            "2. Gecikme Cezası: Tahmini teslim süresini aşan her 1 gecikme günü (`gecikme_gun > 0`) için kargo firmasına "
            "taşıma bedelinin %15'i oranında SLA gecikme kesintisi uygulanır.\n"
            "3. Hasarlı Kargo Sorumluluğu: 'Kargo hasarlı ulaştı' nedeniyle yapılan iadelerde ürün bedelinin %100'ü "
            "ilgili kargo firmasından tazmin edilir ve satıcı puanı düşürülmez."
        ),
    },
    {
        "id": "DOC-03",
        "title": "Satıcı Puanı, Mağaza Performansı ve Yaptırımlar",
        "keywords": [
            "satıcı", "mağaza", "puan", "puanı", "performans", "yıldız", "askıya",
            "kapatma", "uyarı", "rozet", "ceza", "düşük", "baraj",
        ],
        "content": (
            "1. Satıcı Puanı Hesaplaması: Satıcı puanı 10 üzerinden hesaplanır (Müşteri yorum puanı %50, zamanında kargo "
            "gönderimi %30, kusurlu ürün iade oranı %20 ağırlığındadır).\n"
            "2. Yıldız Satıcı Rozeti: Satıcı puanı 9.5 ve üzerinde olan mağazalara 'Yıldız Satıcı' rozeti verilir ve "
            "komisyon oranlarında %2 indirim uygulanır.\n"
            "3. Düşük Performans Yaptırımları: Satıcı puanı 8.0'ın altına düşen mağazalara resmi kalite uyarısı gönderilir. "
            "Puanı 7.0'ın altına düşen mağazaların ürünleri arama sonuçlarında geri plana alınır ve kampanya katılımları kısıtlanır."
        ),
    },
    {
        "id": "DOC-04",
        "title": "Komisyon Oranları ve Satıcı Hak Ediş Ödeme Takvimi",
        "keywords": [
            "komisyon", "oran", "oranı", "ödeme", "hak ediş", "hakediş", "kesinti",
            "vade", "ne zaman", "kategori", "elektronik", "moda",
        ],
        "content": (
            "1. Kategori Bazlı Komisyon Oranları: TrentSepet pazaryerinde komisyon oranları kategoriye göre değişir: "
            "Kitap & Kırtasiye (%10-11), Elektronik (%12), Otomotiv & Yapı Market (%13), Süpermarket (%14), Ev & Yaşam (%15), "
            "Spor & Outdoor (%16), Anne & Bebek (%17), Moda & Giyim (%18), Ayakkabı & Çanta (%19), Kozmetik (%20).\n"
            "2. Hak Ediş Ödeme Vadesi: Sipariş müşteriye teslim edildikten ve 14 günlük iade süresi tamamlandıktan sonraki "
            "ilk Çarşamba günü, komisyon ve varsa kupon payı düşülerek satıcının banka hesabına ödenir."
        ),
    },
    {
        "id": "DOC-05",
        "title": "İndirim Kuponu ve Kampanya Maliyet Paylaşımı Kuralları",
        "keywords": [
            "kupon", "indirim", "kampanya", "alt limit", "maliyet", "hosgeldin100",
            "yazfirsati250", "mega500", "efsane750", "sepette50", "moda150",
        ],
        "content": (
            "1. Kupon Kullanım Şartı: Her kuponun bir sepet alt limiti (`alt_limit`) vardır. Sepet tutarı alt limitin "
            "altındaysa kupon uygulanamaz ve bir siparişte en fazla 1 adet kupon kullanılabilir.\n"
            "2. Maliyet Paylaşımı: 'HOSGELDIN100' (Yeni Üye Kampanyası) kuponunun tamamı TrentSepet tarafından karşılanır. "
            "Diğer sezonluk kuponların (YAZFIRSATI250, MEGA500, EFSANE750 vb.) indirim tutarının %50'si TrentSepet, "
            "%50'si ürünü satan mağaza tarafından karşılanır."
        ),
    },
    {
        "id": "DOC-06",
        "title": "TrentSepet Resmi Finansal ve Analitik Terimler Sözlüğü",
        "keywords": [
            "net ciro", "brüt ciro", "tanım", "nasıl hesaplanır", "formül",
            "sipariş sayısı", "satılan ürün adedi", "sözlük", "metrik",
        ],
        "content": (
            "1. Sipariş Sayısı vs Satılan Ürün Adedi: 'Sipariş Sayısı' verilen toplam sipariş fişi adedidir (`COUNT(*)`). "
            "'Satılan Ürün Adedi' ise bu siparişlerin içindeki toplam ürün parça sayısıdır (`SUM(adet)`).\n"
            "2. Brüt Ciro: Kupon indirimleri düşüldükten sonra müşterilerin ödediği toplam sipariş tutarıdır (`SUM(toplam_tutar)`).\n"
            "3. Net Ciro: Brüt cirodan SADECE durumu 'Onaylandı' olan iadelerin (`iade_tutari`) düşülmesiyle elde edilen "
            "gerçekleşmiş net gelirdir. 'İncelemede' olan iadeler onaylanana kadar net cirodan düşülmez."
        ),
    },
]


# 🎯 ALTIN STANDART SQL ÖRNEK KÜTÜPHANESİ (FEW-SHOT EXAMPLES)
# LLM karmaşık bir SQL sorusuyla karşılaştığında, soruya en çok benzeyen 2-3 örneği buradan seçip kopya olarak alır.
SQL_FEW_SHOT_EXAMPLES = [
    {
        "id": "FS-01",
        "topic": "Kategori Bazlı Satılan Ürün Adedi ve Ciro",
        "keywords": ["kategori", "en çok satılan", "ürün adedi", "kategorilere göre", "satış"],
        "question": "Kategorilere göre toplam satılan ürün adedi ve toplam ciro nedir?",
        "sql": (
            "SELECT k.kategori_adi, SUM(s.adet) AS satilan_urun_adedi, ROUND(SUM(s.toplam_tutar), 2) AS toplam_ciro\n"
            "FROM siparisler s\n"
            "JOIN urunler u ON s.urun_id = u.id\n"
            "JOIN kategoriler k ON u.kategori_id = k.id\n"
            "GROUP BY k.kategori_adi\n"
            "ORDER BY satilan_urun_adedi DESC;"
        ),
    },
    {
        "id": "FS-02",
        "topic": "Satıcı Mağaza Cirosu, Puanı ve Sipariş Sayısı",
        "keywords": ["satıcı", "mağaza", "ciro", "puan", "en çok satış yapan satıcı"],
        "question": "En çok ciro yapan ilk 5 satıcı mağaza, puanları ve sipariş sayıları nedir?",
        "sql": (
            "SELECT st.satici_adi, st.sehir, st.satici_puani, COUNT(sp.id) AS siparis_sayisi, ROUND(SUM(sp.toplam_tutar), 2) AS toplam_ciro\n"
            "FROM siparisler sp\n"
            "JOIN urunler u ON sp.urun_id = u.id\n"
            "JOIN saticilar st ON u.satici_id = st.id\n"
            "GROUP BY st.id, st.satici_adi, st.sehir, st.satici_puani\n"
            "ORDER BY toplam_ciro DESC\n"
            "LIMIT 5;"
        ),
    },
    {
        "id": "FS-03",
        "topic": "Kargo Firması Gecikme Analizi",
        "keywords": ["kargo", "gecikme", "geciken", "teslimat", "lojistik", "firma"],
        "question": "Kargo firmalarına göre geciken sipariş sayısı ve toplam gecikme gün sayısı nedir?",
        "sql": (
            "SELECT kargo_firmasi, COUNT(*) AS toplam_kargo, "
            "SUM(CASE WHEN gecikme_gun > 0 THEN 1 ELSE 0 END) AS geciken_kargo_sayisi, "
            "SUM(gecikme_gun) AS toplam_gecikme_gun\n"
            "FROM kargolar\n"
            "GROUP BY kargo_firmasi\n"
            "ORDER BY toplam_gecikme_gun DESC;"
        ),
    },
    {
        "id": "FS-04",
        "topic": "İade Nedenleri ve İade Tutarı Analizi",
        "keywords": ["iade", "neden", "sebep", "iade tutarı", "onaylanan"],
        "question": "İade nedenlerine göre toplam iade sayısı ve toplam iade tutarı nedir?",
        "sql": (
            "SELECT iade_nedeni, COUNT(*) AS iade_sayisi, ROUND(SUM(iade_tutari), 2) AS toplam_iade_tutari\n"
            "FROM iadeler\n"
            "GROUP BY iade_nedeni\n"
            "ORDER BY iade_sayisi DESC;"
        ),
    },
    {
        "id": "FS-05",
        "topic": "Aylık Satış ve Ciro Trendi (Tarih Analizi)",
        "keywords": ["aylık", "aylara göre", "tarih", "yıl", "trend", "zaman", "hangi ay"],
        "question": "Aylara göre toplam sipariş sayısı ve toplam ciro dağılımı nasıldır?",
        "sql": (
            "SELECT strftime('%Y-%m', siparis_tarihi) AS yil_ay, COUNT(*) AS siparis_sayisi, "
            "ROUND(SUM(toplam_tutar), 2) AS aylik_ciro\n"
            "FROM siparisler\n"
            "GROUP BY yil_ay\n"
            "ORDER BY yil_ay ASC;"
        ),
    },
    {
        "id": "FS-06",
        "topic": "Müşteri Yorumları ve Yıldız Puanı Analizi",
        "keywords": ["yorum", "puan", "yıldız", "memnuniyet", "en düşük puanlı", "en yüksek puanlı"],
        "question": "Ortalama müşteri yorum puanı en düşük olan ilk 5 ürün hangileridir?",
        "sql": (
            "SELECT u.urun_adi, COUNT(my.id) AS yorum_sayisi, ROUND(AVG(my.puan), 2) AS ortalama_puan\n"
            "FROM musteri_yorumlari my\n"
            "JOIN urunler u ON my.urun_id = u.id\n"
            "GROUP BY u.id, u.urun_adi\n"
            "HAVING yorum_sayisi >= 3\n"
            "ORDER BY ortalama_puan ASC\n"
            "LIMIT 5;"
        ),
    },
    {
        "id": "FS-07",
        "topic": "İndirim Kuponu ve Kampanya Performansı",
        "keywords": ["kupon", "indirim", "kampanya", "kod", "kupon kodu"],
        "question": "Kupon kodlarına göre kullanım sayısı, yapılan toplam indirim ve sağlanan ciro nedir?",
        "sql": (
            "SELECT ik.kupon_kodu, ik.kampanya_adi, COUNT(s.id) AS kullanim_sayisi, "
            "ROUND(SUM(s.indirim_tutari), 2) AS toplam_indirim, ROUND(SUM(s.toplam_tutar), 2) AS saglanan_ciro\n"
            "FROM siparisler s\n"
            "JOIN indirim_kuponlari ik ON s.kupon_id = ik.id\n"
            "GROUP BY ik.id, ik.kupon_kodu, ik.kampanya_adi\n"
            "ORDER BY kullanim_sayisi DESC;"
        ),
    },
    {
        "id": "FS-08",
        "topic": "Şehir Bazlı Müşteri ve Sipariş Analizi",
        "keywords": ["şehir", "il", "şehirlere göre", "istanbul", "ankara", "izmir", "müşteri"],
        "question": "Müşteri şehirlerine göre toplam sipariş sayısı ve toplam harcama tutarı nedir?",
        "sql": (
            "SELECT m.sehir, COUNT(s.id) AS siparis_sayisi, ROUND(SUM(s.toplam_tutar), 2) AS toplam_harcama\n"
            "FROM siparisler s\n"
            "JOIN musteriler m ON s.musteri_id = m.id\n"
            "GROUP BY m.sehir\n"
            "ORDER BY toplam_harcama DESC;"
        ),
    },
    {
        "id": "FS-09",
        "topic": "Net Ciro ve Brüt Ciro Hesaplaması",
        "keywords": ["net ciro", "brüt ciro", "toplam ciro", "gelir"],
        "question": "Brüt ciro, onaylanan iade tutarı ve net ciro nedir?",
        "sql": (
            "SELECT "
            "(SELECT ROUND(SUM(toplam_tutar), 2) FROM siparisler) AS brut_ciro, "
            "(SELECT ROUND(COALESCE(SUM(iade_tutari), 0), 2) FROM iadeler WHERE iade_durumu = 'Onaylandı') AS onaylanan_iade, "
            "(SELECT ROUND(SUM(toplam_tutar), 2) FROM siparisler) - "
            "(SELECT ROUND(COALESCE(SUM(iade_tutari), 0), 2) FROM iadeler WHERE iade_durumu = 'Onaylandı') AS net_ciro;"
        ),
    },
    {
        "id": "FS-10",
        "topic": "Satıcı Bazlı İade Oranı ve Sorunlu Mağaza Analizi",
        "keywords": ["en çok iade alan satıcı", "sorunlu satıcı", "satıcı iade", "mağaza iade"],
        "question": "En çok ürün iadesi alan ilk 5 satıcı mağaza ve toplam iade tutarları nedir?",
        "sql": (
            "SELECT st.satici_adi, st.satici_puani, COUNT(i.id) AS iade_sayisi, ROUND(SUM(i.iade_tutari), 2) AS toplam_iade_tutari\n"
            "FROM iadeler i\n"
            "JOIN siparisler sp ON i.siparis_id = sp.id\n"
            "JOIN urunler u ON sp.urun_id = u.id\n"
            "JOIN saticilar st ON u.satici_id = st.id\n"
            "GROUP BY st.id, st.satici_adi, st.satici_puani\n"
            "ORDER BY iade_sayisi DESC\n"
            "LIMIT 5;"
        ),
    },
]


def tokenize_turkish(text: str) -> set[str]:
    """Metni küçük harfe çevirip anlamlı kelime köklerine / parçalarına ayırır."""
    lowered = text.lower().replace("İ", "i").replace("I", "ı")
    words = re.findall(r"[a-zçğıöşü0-9]+", lowered)
    return {w for w in words if len(w) >= 2}


def get_embeddings_batch(texts: list[str]) -> list[list[float]]:
    """
    🧬 TOPLU EMBEDDING (BATCH EMBEDDING):
    Birden fazla metni tek bir HTTP isteğiyle Ollama `paraphrase-multilingual` modeline
    gönderip hepsinin anlam vektörlerini tek seferde ve çok daha hızlı alır.
    """
    payload = {
        "model": EMBED_MODEL,
        "input": texts,
        "truncate": True,
        "keep_alive": "30m",
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_EMBED_URL,
        data=data,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as response:
        result = json.loads(response.read().decode("utf-8"))
        embeddings = result.get("embeddings")
        if embeddings and isinstance(embeddings, list) and len(embeddings) == len(texts):
            return embeddings
        if "embedding" in result and len(texts) == 1:
            return [result["embedding"]]
        raise ValueError("Ollama embed API geçerli vektör listesi döndürmedi.")


def get_embedding(text: str) -> list[float]:
    """Tek bir Türkçe metnin anlam vektörünü döndürür."""
    return get_embeddings_batch([text])[0]


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """
    📐 KOSİNÜS BENZERLİĞİ (COSINE SIMILARITY):
    İki anlam vektörü arasındaki kosinüs benzerliğini hesaplar (0.0 ile 1.0 arası).
    1.0 = Anlamca birebir aynı, 0.0 = Hiç alakası yok.
    """
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


def _load_vector_cache() -> dict[str, list[float]]:
    """Diskteki `vector_cache.json` önbelleğini okur."""
    global _MEMORY_VECTOR_CACHE
    if _MEMORY_VECTOR_CACHE is not None:
        return _MEMORY_VECTOR_CACHE

    if VECTOR_CACHE_PATH.exists():
        try:
            data = json.loads(VECTOR_CACHE_PATH.read_text(encoding="utf-8"))
            if data.get("model") == EMBED_MODEL and isinstance(data.get("vectors"), dict):
                _MEMORY_VECTOR_CACHE = data["vectors"]
                return _MEMORY_VECTOR_CACHE
        except Exception:
            pass

    _MEMORY_VECTOR_CACHE = {}
    return _MEMORY_VECTOR_CACHE


def _save_vector_cache(cache: dict[str, list[float]]) -> None:
    """Hesaplanan vektörleri diske (`vector_cache.json`) kaydeder."""
    payload = {
        "model": EMBED_MODEL,
        "vectors": cache,
    }
    VECTOR_CACHE_PATH.write_text(json.dumps(payload), encoding="utf-8")


def _content_hash(text: str) -> str:
    """Metnin içeriğine göre kısa hash üretir; metin değişirse önbellek otomatik yenilenir."""
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:10]


def ensure_cached_embeddings(items: list[tuple[str, str]]) -> dict[str, list[float]]:
    """
    Eksik veya içeriği değişmiş vektörleri tek bir toplu (batch) istekte hesaplayıp
    `vector_cache.json` önbelleğine kaydeder.
    """
    cache = _load_vector_cache()
    keyed_items = [(f"{key}:{_content_hash(text)}", key, text) for key, text in items]
    missing = [(hkey, text) for hkey, _, text in keyed_items if hkey not in cache]
    if missing:
        hkeys = [hk for hk, _ in missing]
        texts = [t for _, t in missing]
        vectors = get_embeddings_batch(texts)
        for hk, v in zip(hkeys, vectors):
            cache[hk] = v
        _save_vector_cache(cache)

    return {orig_key: cache[hkey] for hkey, orig_key, _ in keyed_items}


def _lexical_similarity(query: str, keywords: list[str], title: str, body: str) -> float:
    """
    🔤 KELİME / KOD EŞLEŞME SKORU (0.0 - 1.0):
    Özellikle 'HOSGELDIN100', 'DOC-04', 'SLA' gibi özel kod ve kesin terim aramalarını güçlendirir.
    """
    q_lower = query.lower()
    query_tokens = tokenize_turkish(query)
    if not query_tokens:
        return 0.0

    raw_score = 0.0
    title_tokens = tokenize_turkish(title)
    body_tokens = tokenize_turkish(body)

    for kw in keywords:
        kw_lower = kw.lower()
        if kw_lower in q_lower:
            raw_score += 3.0
        else:
            for qt in query_tokens:
                if len(qt) >= 4 and (qt.startswith(kw_lower[:4]) or kw_lower.startswith(qt[:4])):
                    raw_score += 1.2

    raw_score += len(query_tokens.intersection(title_tokens)) * 2.0
    raw_score += len(query_tokens.intersection(body_tokens)) * 0.8

    # Doygunluk eğrisi ile 0.0 - 1.0 aralığına normalize et
    return min(1.0, raw_score / (raw_score + 6.0)) if raw_score > 0 else 0.0


def _keyword_retrieve_chunks(query: str, top_k: int = 3) -> list[dict]:
    """Yedek (Fallback) Kelime Eşleşmesi araması (Ollama kapalıysa devreye girer)."""
    scored_chunks = []
    for chunk in KNOWLEDGE_BASE_CHUNKS:
        lex = _lexical_similarity(query, chunk["keywords"], chunk["title"], chunk["content"])
        scored_chunks.append((lex, chunk))

    scored_chunks.sort(key=lambda x: x[0], reverse=True)
    best = [
        {**chunk, "similarity_score": round(score * 100, 1), "search_method": "Kelime eşleşmesi (yedek)"}
        for score, chunk in scored_chunks
        if score > 0
    ][:top_k]
    if not best:
        best = [
            {**chunk, "similarity_score": 0.0, "search_method": "Kelime eşleşmesi (yedek)"}
            for _, chunk in scored_chunks[:1]
        ]
    return best


def retrieve_relevant_chunks(
    query: str,
    top_k: int = 2,
    min_score: float = 0.35,
    max_gap_from_top: float = 0.10,
) -> list[dict]:
    """
    🧬 HİBRİT RAG ARAMA (%75 Vektör Kosinüs Benzerliği + %25 Kelime/Kod Eşleşmesi):
    - 1. sıradaki en alakalı dokümanı her zaman döndürür.
    - 2. ve sonraki dokümanları yalnızca `min_score` eşiğini geçiyorsa ve 1. dokümana yakınsa
      (`max_gap_from_top`) ekler; böylece alakasız dokümanların LLM'i kirletmesini engeller.
    """
    try:
        doc_items = [
            (f"doc:{chunk['id']}", f"{chunk['title']}\n{chunk['content']}")
            for chunk in KNOWLEDGE_BASE_CHUNKS
        ]
        vectors = ensure_cached_embeddings(doc_items)
        query_vec = get_embedding(query)

        scored_chunks = []
        for chunk in KNOWLEDGE_BASE_CHUNKS:
            vec_sim = cosine_similarity(query_vec, vectors[f"doc:{chunk['id']}"])
            lex_sim = _lexical_similarity(query, chunk["keywords"], chunk["title"], chunk["content"])
            hybrid_sim = (0.75 * vec_sim) + (0.25 * lex_sim)
            scored_chunks.append((hybrid_sim, vec_sim, lex_sim, chunk))

        scored_chunks.sort(key=lambda x: x[0], reverse=True)
        top_score = scored_chunks[0][0]

        selected = []
        for idx, (hybrid_sim, vec_sim, lex_sim, chunk) in enumerate(scored_chunks[:top_k]):
            if idx == 0 or (hybrid_sim >= min_score and (top_score - hybrid_sim) <= max_gap_from_top):
                selected.append(
                    {
                        **chunk,
                        "similarity_score": round(hybrid_sim * 100, 1),
                        "vector_score": round(vec_sim * 100, 1),
                        "lexical_score": round(lex_sim * 100, 1),
                        "search_method": f"Hibrit ({EMBED_MODEL})",
                    }
                )
        return selected
    except Exception:
        return _keyword_retrieve_chunks(query, top_k=top_k)


def _keyword_retrieve_few_shot(query: str, top_k: int = 2) -> list[dict]:
    """Yedek (Fallback) Kelime Eşleşmesi ile Few-Shot seçimi."""
    scored_examples = []
    for ex in SQL_FEW_SHOT_EXAMPLES:
        lex = _lexical_similarity(query, ex["keywords"], ex["topic"], ex["question"])
        scored_examples.append((lex, ex))

    scored_examples.sort(key=lambda x: x[0], reverse=True)
    best = [
        {**ex, "similarity_score": round(score * 100, 1), "search_method": "Kelime eşleşmesi (yedek)"}
        for score, ex in scored_examples
        if score > 0
    ][:top_k]
    if not best:
        best = [
            {**ex, "similarity_score": 0.0, "search_method": "Kelime eşleşmesi (yedek)"}
            for _, ex in scored_examples[:top_k]
        ]
    return best


def retrieve_few_shot_examples(query: str, top_k: int = 2) -> list[dict]:
    """
    🎯 HİBRİT DİNAMİK FEW-SHOT SQL SEÇİCİ (%75 Vektör + %25 Kelime):
    Kullanıcının sorusuna en yakın `top_k` (2) Altın Standart SQL örneğini döndürür.
    """
    try:
        fs_items = [
            (f"fs:{ex['id']}", f"{ex['topic']}: {ex['question']}")
            for ex in SQL_FEW_SHOT_EXAMPLES
        ]
        vectors = ensure_cached_embeddings(fs_items)
        query_vec = get_embedding(query)

        scored_examples = []
        for ex in SQL_FEW_SHOT_EXAMPLES:
            vec_sim = cosine_similarity(query_vec, vectors[f"fs:{ex['id']}"])
            lex_sim = _lexical_similarity(query, ex["keywords"], ex["topic"], ex["question"])
            hybrid_sim = (0.75 * vec_sim) + (0.25 * lex_sim)
            scored_examples.append((hybrid_sim, vec_sim, lex_sim, ex))

        scored_examples.sort(key=lambda x: x[0], reverse=True)
        return [
            {
                **ex,
                "similarity_score": round(hybrid_sim * 100, 1),
                "vector_score": round(vec_sim * 100, 1),
                "lexical_score": round(lex_sim * 100, 1),
                "search_method": f"Hibrit ({EMBED_MODEL})",
            }
            for hybrid_sim, vec_sim, lex_sim, ex in scored_examples[:top_k]
        ]
    except Exception:
        return _keyword_retrieve_few_shot(query, top_k=top_k)


# 🧭 SEMANTİK ROUTER (VEKTÖR TABANLI YÖNLENDİRİCİ) ÖRNEK CÜMLELERİ
ROUTE_UTTERANCES: dict[str, list[str]] = {
    "HIBRIT_SQL_RAG": [
        "Yıldız Satıcı rozetini hak eden mağazalar hangileri ve hangi komisyon avantajını alacaklar?",
        "Satıcı puanı şirket barajının altında kalan mağazalar hangileri ve bunlara hangi yaptırımlar uygulanmalı?",
        "Kargo firmalarının geciken sipariş sayılarını bul ve şirket SLA kurallarına göre hangi cezalara tabi olduklarını açıkla",
        "Kurallara göre kalite uyarısı veya kısıtlama alması gereken satıcı mağazalar kimler?",
        "Hasarlı kargo nedeniyle tazminat kesilecek kargo firmaları ve toplam iade tutarları nelerdir?",
    ],
    "SQL_VERITABANI": [
        "En çok ciro yapan ilk 5 satıcı mağaza hangileri?",
        "Kategorilere göre toplam satılan ürün adedi ve toplam ciro nedir?",
        "Kargo firmalarına göre toplam gecikme gün sayısı nedir?",
        "İade nedenlerine göre iade sayısı ve toplam iade tutarı nedir?",
        "Toplam sipariş sayısı ve net ciro kaç TL'dir?",
        "Peki sadece İstanbul'daki satıcılar için aynı listeyi getir",
        "Şehirlere göre müşteri sayısı ve toplam harcama dağılımı nasıldır?",
    ],
    "BILGI_BANKASI_RAG": [
        "İade süresi kaç gündür ve hangi ürünlerde iade kabul edilmez?",
        "Müşteri parfümün ambalajını açıp beğenmedi, parasını geri alabilir mi?",
        "Kargo firmalarına uygulanan gecikme cezası SLA kuralları nedir?",
        "Satıcı puanı 8.0 veya 7.0 altına düşerse ne olur? Yıldız satıcı şartı nedir?",
        "Satıcı hak ediş ödemeleri ne zaman yapılır ve kategori komisyon oranları nedir?",
        "Kupon maliyeti nasıl paylaşılır ve net ciro formülü nasıl hesaplanır?",
    ],
    "GENEL_SOHBET": [
        "Merhaba, nasılsın?",
        "Selam, bugün keyifler nasıl?",
        "Çok teşekkür ederim, eline sağlık.",
        "Sen kimsin ve bana nasıl yardımcı olabilirsin?",
        "Günaydın, kolay gelsin.",
    ],
}


def semantic_route_intent(
    query: str,
    min_confidence: float = 0.42,
) -> tuple[str | None, float]:
    """
    🧭 SEMANTİK ROUTER (EMBEDDING TABANLI NİYET SINIFLANDIRICI):
    Kullanıcının sorusunun vektörünü 4 rotanın örnek cümle vektörleriyle Kosinüs Benzerliği
    üzerinden karşılaştırır. En yüksek ortalama benzerliği veren rotayı ve güven skorunu döndürür.
    Eğer en iyi skor `min_confidence` altındaysa (None, skor) döner ve LLM yedek yönlendirici devreye girer.
    """
    try:
        items = []
        for route_name, utterances in ROUTE_UTTERANCES.items():
            for idx, utt in enumerate(utterances):
                items.append((f"route:{route_name}:{idx}", utt))

        vectors = ensure_cached_embeddings(items)
        query_vec = get_embedding(query)

        route_scores: list[tuple[float, str]] = []
        for route_name, utterances in ROUTE_UTTERANCES.items():
            sims = [
                cosine_similarity(query_vec, vectors[f"route:{route_name}:{idx}"])
                for idx in range(len(utterances))
            ]
            sims.sort(reverse=True)
            # En yakın 2 örnek cümlenin ağırlıklı ortalaması (en yakın %70, 2. yakın %30)
            top1 = sims[0]
            top2 = sims[1] if len(sims) > 1 else top1
            score = (0.70 * top1) + (0.30 * top2)
            route_scores.append((score, route_name))

        route_scores.sort(key=lambda x: x[0], reverse=True)
        best_score, best_route = route_scores[0]
        if best_score >= min_confidence:
            return best_route, round(best_score, 3)
        return None, round(best_score, 3)
    except Exception:
        return None, 0.0
