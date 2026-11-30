import time
from database import get_db_schema
from knowledge_base import retrieve_few_shot_examples
from main import execute_with_self_correction, question_to_sql, run_sql_query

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
            "status": "✅ Başarılı" if is_correct else "❌ Yanlış Sonuç",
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
            "status": f"❌ Hata ({e})",
            "is_correct": False,
            "latency_sec": elapsed,
            "retries": 2,
            "generated_sql": initial_sql if "initial_sql" in locals() else "",
            "expected_sql": expected_sql,
            "actual_preview": f"Hata: {e}",
            "expected_preview": str(expected_rows[:3]),
        }
