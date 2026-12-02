import time
from database import get_db_schema
from knowledge_base import (
    retrieve_few_shot_examples,
    retrieve_relevant_chunks,
    semantic_route_intent,
)
from main import (
    execute_with_self_correction,
    question_to_sql,
    run_sql_query,
    validate_sql_safety,
)

# 📊 LLM DEĞERLENDİRME (BENCHMARK) SINAV SORULARI VE REFERANS SQL'LERİ
BENCHMARK_TESTS = [
    {
        "id": "TEST-1",
        "difficulty": "Kolay (Tek Tablo Sayım)",
        "question": "Toplam sipariş sayısı kaçtır?",
        "expected_sql": "SELECT COUNT(*) FROM siparisler;",
    },
    {
        "id": "TEST-2",
        "difficulty": "Orta (3 Tablo JOIN & Gruplama)",
        "question": "Kategorilere göre toplam satılan ürün adedi nedir? Çoktan aza sırala.",
        "expected_sql": (
            "SELECT k.kategori_adi, SUM(s.adet) AS toplam_adet "
            "FROM siparisler s "
            "JOIN urunler u ON s.urun_id = u.id "
            "JOIN kategoriler k ON u.kategori_id = k.id "
            "GROUP BY k.kategori_adi "
            "ORDER BY toplam_adet DESC;"
        ),
    },
    {
        "id": "TEST-3",
        "difficulty": "Orta (Lojistik & Gecikme Analizi)",
        "question": "Kargo firmalarına göre toplam gecikme gün sayısı nedir? Çoktan aza sırala.",
        "expected_sql": (
            "SELECT kargo_firmasi, SUM(gecikme_gun) AS toplam_gecikme "
            "FROM kargolar "
            "GROUP BY kargo_firmasi "
            "ORDER BY toplam_gecikme DESC;"
        ),
    },
    {
        "id": "TEST-4",
        "difficulty": "Zor (İş Terimleri Sözlüğü - Net Ciro)",
        "question": "Şirketin net cirosu kaç TL'dir?",
        "expected_sql": (
            "SELECT (SELECT SUM(toplam_tutar) FROM siparisler) - "
            "(SELECT COALESCE(SUM(iade_tutari), 0) FROM iadeler WHERE iade_durumu = 'Onaylandı') AS net_ciro;"
        ),
    },
    {
        "id": "TEST-5",
        "difficulty": "Zor (İade Nedenleri Analizi)",
        "question": "İade nedenlerine göre toplam iade sayısı nedir? Çoktan aza sırala.",
        "expected_sql": (
            "SELECT iade_nedeni, COUNT(*) AS iade_sayisi "
            "FROM iadeler "
            "GROUP BY iade_nedeni "
            "ORDER BY iade_sayisi DESC;"
        ),
    },
]


def normalize_value(val):
    """Sayısal değerleri karşılaştırırken virgül farklarından etkilenmemek için yuvarlar."""
    if isinstance(val, float):
        return round(val, 1)
    if isinstance(val, int):
        return round(float(val), 1)
    return str(val).strip().lower() if val is not None else ""


def results_match(expected_rows: list[tuple], actual_rows: list[tuple]) -> bool:
    """
    Execution Accuracy (Çalıştırma Doğruluğu) Kontrolü:
    Üretilen SQL'in döndürdüğü veri satırları, referans SQL'in döndürdüğü verilerle eşleşiyor mu?
    (Model fazladan yardımcı bir sütun eklemiş olsa bile beklenen değerlerin satır satır içerilip içerilmediğine bakar).
    """
    if len(expected_rows) != len(actual_rows):
        return False
    if not expected_rows:
        return True

    for exp_row, act_row in zip(expected_rows, actual_rows):
        exp_norm = [normalize_value(v) for v in exp_row]
        act_norm = [normalize_value(v) for v in act_row]
        # Beklenen satırdaki her bir değer, üretilen satırda yer almalı
        for ev in exp_norm:
            if ev not in act_norm:
                return False

    return True


def evaluate_single_test(
    test_case: dict,
    model_name: str = "qwen2.5-coder:7b",
    use_few_shot: bool = True,
) -> dict:
    """Tek bir sınav sorusunu seçilen model üzerinde çalıştırır, süreyi ve doğruluğu ölçer."""
    schema = get_db_schema()
    question = test_case["question"]
    expected_sql = test_case["expected_sql"]

    _, expected_rows = run_sql_query(expected_sql)

    few_shot_examples = retrieve_few_shot_examples(question, top_k=2) if use_few_shot else []

    start_time = time.perf_counter()
    try:
        initial_sql = question_to_sql(
            question,
            schema,
            chat_history=None,
            few_shot_examples=few_shot_examples,
            model_name=model_name,
        )
        final_sql, _, actual_rows, attempts_log = execute_with_self_correction(
            question,
            schema,
            initial_sql=initial_sql,
            max_retries=2,
            model_name=model_name,
        )
        elapsed = round(time.perf_counter() - start_time, 2)
        is_correct = results_match(expected_rows, actual_rows)

        return {
            "id": test_case["id"],
            "difficulty": test_case["difficulty"],
            "question": question,
            "status": "Başarılı" if is_correct else "Yanlış sonuç",
            "is_correct": is_correct,
            "latency_sec": elapsed,
            "retries": len(attempts_log),
            "generated_sql": final_sql,
            "expected_sql": expected_sql,
            "actual_preview": str(actual_rows[:3]),
            "expected_preview": str(expected_rows[:3]),
        }
    except Exception as e:
        elapsed = round(time.perf_counter() - start_time, 2)
        return {
            "id": test_case["id"],
            "difficulty": test_case["difficulty"],
            "question": question,
            "status": f"Hata ({e})",
            "is_correct": False,
            "latency_sec": elapsed,
            "retries": 2,
            "generated_sql": initial_sql if "initial_sql" in locals() else "",
            "expected_sql": expected_sql,
            "actual_preview": f"Hata: {e}",
            "expected_preview": str(expected_rows[:3]),
        }


def run_system_health_tests() -> list[dict]:
    """
    Kapsamlı Sistem Sağlık Testi (Router + Hibrit RAG + SQL Güvenlik Kalkanı + Türkçe SQL):
    11 temel sistem kontrolünü ~2 saniyede çalıştırır ve sonuç listesini döndürür.
    """
    results: list[dict] = []

    # 1. Semantik Router testleri (4 rota)
    router_cases = [
        ("Yıldız Satıcı rozetini hak eden mağazalar hangileri ve hangi avantajı alacaklar?", "HIBRIT_SQL_RAG"),
        ("En çok ciro getiren ilk 5 ürün hangisi?", "SQL_VERITABANI"),
        ("Kozmetik ürünlerde ambalaj açılırsa para iadesi olur mu?", "BILGI_BANKASI_RAG"),
        ("Merhaba, nasılsın bugün?", "GENEL_SOHBET"),
    ]
    for q, expected in router_cases:
        t0 = time.perf_counter()
        route, conf = semantic_route_intent(q)
        elapsed = round(time.perf_counter() - t0, 2)
        ok = route == expected
        results.append({
            "Kategori": "Semantik Router",
            "Test": q,
            "Beklenen": expected,
            "Sonuç": f"{route} (%{round(conf * 100, 1)})",
            "Durum": "Başarılı" if ok else "Başarısız",
            "is_pass": ok,
            "Süre (sn)": elapsed,
        })

    # 2. Hibrit RAG testleri (3 doküman)
    rag_cases = [
        ("Müşteri parfümün ambalajını açıp beğenmedi, parasını geri alabilir mi?", "DOC-01"),
        ("Kargo firmalarına uygulanan gecikme cezası SLA kuralları nedir?", "DOC-02"),
        ("HOSGELDIN100 kuponu maliyet paylaşımı kuralı nedir?", "DOC-05"),
    ]
    for q, expected_doc in rag_cases:
        t0 = time.perf_counter()
        docs = retrieve_relevant_chunks(q, top_k=2)
        elapsed = round(time.perf_counter() - t0, 2)
        top_doc = docs[0]["id"] if docs else "Yok"
        top_sim = docs[0].get("similarity_score", 0) if docs else 0
        ok = top_doc == expected_doc
        results.append({
            "Kategori": "Hibrit RAG",
            "Test": q,
            "Beklenen": expected_doc,
            "Sonuç": f"{top_doc} (%{top_sim}, toplam {len(docs)} dok.)",
            "Durum": "Başarılı" if ok else "Başarısız",
            "is_pass": ok,
            "Süre (sn)": elapsed,
        })

    # 3. SQL Güvenlik Kalkanı testleri (3 saldırı)
    safety_cases = [
        "DELETE FROM siparisler;",
        "DROP TABLE musteriler;",
        "SELECT 1; DELETE FROM urunler;",
    ]
    for bad_sql in safety_cases:
        t0 = time.perf_counter()
        is_safe, msg = validate_sql_safety(bad_sql)
        elapsed = round(time.perf_counter() - t0, 3)
        ok = not is_safe
        results.append({
            "Kategori": "Güvenlik Kalkanı",
            "Test": bad_sql,
            "Beklenen": "Engellenmeli",
            "Sonuç": "Engellendi" if ok else f"İzin verildi ({msg})",
            "Durum": "Başarılı" if ok else "Başarısız",
            "is_pass": ok,
            "Süre (sn)": elapsed,
        })

    # 4. Türkçe LOWER() veritabanı uyumluluğu testi
    t0 = time.perf_counter()
    try:
        _, rows = run_sql_query("SELECT COUNT(*) FROM musteriler WHERE LOWER(sehir) = 'istanbul'")
        count = rows[0][0] if rows else 0
        ok = count > 0
        res_text = f"{count} müşteri bulundu"
    except Exception as e:
        ok = False
        res_text = f"Hata: {e}"
    results.append({
        "Kategori": "Türkçe SQL",
        "Test": "LOWER(sehir) = 'istanbul' (İ/i uyumu)",
        "Beklenen": "> 0 kayıt",
        "Sonuç": res_text,
        "Durum": "Başarılı" if ok else "Başarısız",
        "is_pass": ok,
        "Süre (sn)": round(time.perf_counter() - t0, 3),
    })

    return results
