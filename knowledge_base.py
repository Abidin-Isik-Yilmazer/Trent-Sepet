import re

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


def retrieve_relevant_chunks(query: str, top_k: int = 3) -> list[dict]:
    """
    📚 RAG (Retrieval-Augmented Generation) Arama Fonksiyonu:
    Kullanıcının sorusunu Şirket Bilgi Bankası dokümanlarıyla karşılaştırır,
    kelime ve kök benzerliği en yüksek olan `top_k` doküman parçasını (chunk) döndürür.
    """
    query_tokens = tokenize_turkish(query)
    scored_chunks = []

    for chunk in KNOWLEDGE_BASE_CHUNKS:
        score = 0.0
        title_tokens = tokenize_turkish(chunk["title"])
        content_tokens = tokenize_turkish(chunk["content"])

        for kw in chunk["keywords"]:
            kw_lower = kw.lower()
            if kw_lower in query.lower():
                score += 4.0
            else:
                for qt in query_tokens:
                    if len(qt) >= 4 and (qt.startswith(kw_lower[:4]) or kw_lower.startswith(qt[:4])):
                        score += 2.0

        score += len(query_tokens.intersection(title_tokens)) * 2.5
        score += len(query_tokens.intersection(content_tokens)) * 1.0

        scored_chunks.append((score, chunk))

    scored_chunks.sort(key=lambda x: x[0], reverse=True)
    best = [chunk for score, chunk in scored_chunks if score > 0][:top_k]
    if not best:
        best = [chunk for _, chunk in scored_chunks[:2]]
    return best


def retrieve_few_shot_examples(query: str, top_k: int = 2) -> list[dict]:
    """
    🎯 DİNAMİK FEW-SHOT SQL SEÇİCİ (DYNAMIC FEW-SHOT SELECTOR):
    Kullanıcının Türkçe sorusunu 10 Altın Standart SQL Örneği (`SQL_FEW_SHOT_EXAMPLES`) ile
    karşılaştırır ve en çok benzeyen `top_k` (2) örneği seçip döndürür.
    """
    query_lower = query.lower()
    query_tokens = tokenize_turkish(query)
    scored_examples = []

    for ex in SQL_FEW_SHOT_EXAMPLES:
        score = 0.0
        topic_tokens = tokenize_turkish(ex["topic"])
        question_tokens = tokenize_turkish(ex["question"])

        for kw in ex["keywords"]:
            kw_lower = kw.lower()
            if kw_lower in query_lower:
                score += 4.0
            else:
                for qt in query_tokens:
                    if len(qt) >= 4 and (qt.startswith(kw_lower[:4]) or kw_lower.startswith(qt[:4])):
                        score += 2.0

        score += len(query_tokens.intersection(topic_tokens)) * 2.5
        score += len(query_tokens.intersection(question_tokens)) * 1.5

        scored_examples.append((score, ex))

    scored_examples.sort(key=lambda x: x[0], reverse=True)
    best = [ex for score, ex in scored_examples if score > 0][:top_k]
    if not best:
        best = [ex for _, ex in scored_examples[:top_k]]
    return best
