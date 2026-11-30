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

        # 1. Anahtar kelime (keyword) eşleşmesi (en yüksek ağırlık)
        for kw in chunk["keywords"]:
            kw_lower = kw.lower()
            if kw_lower in query.lower():
                score += 4.0
            else:
                for qt in query_tokens:
                    if len(qt) >= 4 and (qt.startswith(kw_lower[:4]) or kw_lower.startswith(qt[:4])):
                        score += 2.0

        # 2. Başlık ve içerik kelime kesişimi
        score += len(query_tokens.intersection(title_tokens)) * 2.5
        score += len(query_tokens.intersection(content_tokens)) * 1.0

        scored_chunks.append((score, chunk))

    scored_chunks.sort(key=lambda x: x[0], reverse=True)
    # En yüksek skorlu top_k dokümanı döndür (eğer hiç eşleşme yoksa ilk 2 genel dokümanı döndür)
    best = [chunk for score, chunk in scored_chunks if score > 0][:top_k]
    if not best:
        best = [chunk for _, chunk in scored_chunks[:2]]
    return best
