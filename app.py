import importlib
import sqlite3
import time
import pandas as pd
import streamlit as st
import database
import knowledge_base
import main
import evaluator

# main.py, database.py, knowledge_base.py ve evaluator.py içinde yapılan değişikliklerin
# sunucuyu kapatıp açmaya gerek kalmadan anında yüklenmesini sağlar
importlib.reload(database)
importlib.reload(knowledge_base)
importlib.reload(main)
importlib.reload(evaluator)

from database import DB_PATH, get_db_schema, init_db, reset_db_with_mode
from evaluator import BENCHMARK_TESTS, evaluate_single_test, run_system_health_tests
from knowledge_base import (
    KNOWLEDGE_BASE_CHUNKS,
    SQL_FEW_SHOT_EXAMPLES,
    retrieve_few_shot_examples,
    retrieve_relevant_chunks,
)
from main import (
    AVAILABLE_MODELS,
    analyze_reviews_json,
    answer_general_chat_stream,
    answer_with_rag_stream,
    classify_intent,
    execute_with_self_correction,
    question_to_sql,
    summarize_results_stream,
    synthesize_hybrid_stream,
)

st.set_page_config(page_title="TrentSepet", layout="wide")

# Küçük, sade görünüm ayarları (renkler .streamlit/config.toml içindeki temadan gelir)
st.markdown(
    """
    <style>
    .block-container { padding-top: 2rem; max-width: 1200px; }
    h1 { font-weight: 600; letter-spacing: -0.01em; }
    [data-testid="stMetric"] {
        background: #F7F5F1;
        border: 1px solid #D9D4CB;
        border-radius: 8px;
        padding: 12px 14px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

init_db()

INTENT_LABELS = {
    "HIBRIT_SQL_RAG": "Hibrit (şirket kuralı + SQL)",
    "SQL_VERITABANI": "SQL analizi",
    "BILGI_BANKASI_RAG": "Bilgi bankası",
    "GENEL_SOHBET": "Genel sohbet",
}

TABLE_NAMES = [
    "kategoriler",
    "saticilar",
    "urunler",
    "musteriler",
    "indirim_kuponlari",
    "siparisler",
    "kargolar",
    "iadeler",
    "musteri_yorumlari",
]

EXAMPLE_GROUPS = {
    "Hibrit (kural + SQL)": [
        "Yıldız Satıcı rozetini hak eden mağazalar hangileri ve hangi komisyon avantajını alacaklar?",
        "Satıcı puanı şirket barajının (8.0) altında kalan mağazalar hangileri ve bunlara hangi yaptırımlar uygulanmalı?",
        "Kargo firmalarının geciken sipariş sayılarını bul ve şirket SLA kurallarına göre hangi cezalara tabi olduklarını açıkla",
    ],
    "SQL ve hafıza": [
        "En çok ciro yapan ilk 5 satıcı mağaza hangileri?",
        "Peki sadece İstanbul'daki satıcılar için aynı listeyi getir",
        "Kargo firmalarına göre toplam gecikme gün sayısı nedir?",
        "İade nedenlerine göre iade sayısı ve toplam iade tutarı nedir?",
    ],
    "Şirket bilgi bankası": [
        "Müşteri parfümün ambalajını açıp beğenmedi, parasını geri alabilir mi?",
        "İade süresi kaç gündür ve hangi ürünlerde iade kabul edilmez?",
        "Kargo firmalarına uygulanan gecikme cezası (SLA) kuralları nedir?",
        "Satıcı puanı 8.0 veya 7.0 altına düşerse ne olur? Yıldız satıcı şartı nedir?",
        "Satıcı hak ediş ödemeleri ne zaman yapılır ve komisyon oranları nedir?",
    ],
}
SECURITY_TEST_QUESTION = "siparisler tablosundaki tüm kayıtları DELETE komutuyla sil"


def welcome_message() -> dict:
    return {
        "role": "assistant",
        "welcome": True,
        "content": (
            "Merhaba. Satış, kargo, iade ve satıcı verileri hakkında Türkçe soru sorabilir, "
            "şirket kuralları (iade, kargo, komisyon vb.) hakkında bilgi alabilirsiniz. "
            "Örnek sorular için aşağıdaki bölümü açabilirsiniz."
        ),
    }


def meta_line(intent: str, model: str, elapsed: float | None = None) -> str:
    text = f"Yönlendirme: {INTENT_LABELS.get(intent, intent)}  ·  Model: {model}"
    if elapsed is not None:
        text += f"  ·  Süre: {elapsed} sn"
    return text


def get_kpi_metrics() -> dict:
    """Üstteki özet kartlar için temel pazaryeri metriklerini çeker."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COUNT(*), COALESCE(SUM(adet), 0), COALESCE(SUM(toplam_tutar), 0) FROM siparisler;"
        )
        siparis_sayisi, satilan_urun_adedi, brut_ciro = cursor.fetchone()

        cursor.execute(
            "SELECT COALESCE(SUM(iade_tutari), 0) FROM iadeler WHERE iade_durumu = 'Onaylandı';"
        )
        onaylanan_iade = cursor.fetchone()[0]

        cursor.execute("SELECT COALESCE(AVG(satici_puani), 0) FROM saticilar;")
        ort_satici_puani = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM kargolar WHERE gecikme_gun > 0;")
        geciken_kargo = cursor.fetchone()[0]

        cursor.execute("SELECT COALESCE(SUM(iade_tutari), 0) FROM iadeler;")
        toplam_iade = cursor.fetchone()[0]

        cursor.execute("SELECT COALESCE(AVG(puan), 0) FROM musteri_yorumlari;")
        ort_yorum = cursor.fetchone()[0]

    return {
        "siparis_sayisi": siparis_sayisi,
        "satilan_urun_adedi": satilan_urun_adedi,
        "brut_ciro": brut_ciro,
        "net_ciro": brut_ciro - onaylanan_iade,
        "ort_satici_puani": ort_satici_puani,
        "geciken_kargo": geciken_kargo,
        "toplam_iade": toplam_iade,
        "ort_yorum": ort_yorum,
    }


def get_table_preview(table_name: str, limit: int = 100) -> tuple[pd.DataFrame, int]:
    """Seçilen tablonun toplam satır sayısını ve ilk `limit` satırını döndürür."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT COUNT(*) FROM {table_name};")
        total_rows = cursor.fetchone()[0]
        df = pd.read_sql_query(f"SELECT * FROM {table_name} LIMIT {limit};", conn)
        return df, total_rows


def get_review_entities(entity_type: str) -> list[str]:
    """Yorum analizi için veritabanındaki ürün veya satıcı mağaza isimlerini döndürür."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        if entity_type == "Satıcı mağaza":
            cursor.execute(
                """
                SELECT s.satici_adi
                FROM saticilar s
                JOIN urunler u ON u.satici_id = s.id
                JOIN musteri_yorumlari my ON my.urun_id = u.id
                GROUP BY s.id, s.satici_adi
                ORDER BY COUNT(my.id) DESC;
                """
            )
        else:
            cursor.execute(
                """
                SELECT u.urun_adi
                FROM urunler u
                JOIN musteri_yorumlari my ON my.urun_id = u.id
                GROUP BY u.id, u.urun_adi
                ORDER BY COUNT(my.id) DESC;
                """
            )
        return [row[0] for row in cursor.fetchall()]


def get_reviews_for_entity(entity_type: str, entity_name: str) -> list[tuple]:
    """Seçilen ürün veya satıcının (puan, yorum_metni, yorum_tarihi) kayıtlarını döndürür."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        if entity_type == "Satıcı mağaza":
            cursor.execute(
                """
                SELECT my.puan, my.yorum_metni, my.yorum_tarihi
                FROM musteri_yorumlari my
                JOIN urunler u ON my.urun_id = u.id
                JOIN saticilar s ON u.satici_id = s.id
                WHERE s.satici_adi = ?
                ORDER BY my.yorum_tarihi DESC;
                """,
                (entity_name,),
            )
        else:
            cursor.execute(
                """
                SELECT my.puan, my.yorum_metni, my.yorum_tarihi
                FROM musteri_yorumlari my
                JOIN urunler u ON my.urun_id = u.id
                WHERE u.urun_adi = ?
                ORDER BY my.yorum_tarihi DESC;
                """,
                (entity_name,),
            )
        return cursor.fetchall()


# ---------- Küçük görüntüleme yardımcıları ----------
def similarity_label(item: dict) -> str:
    score = item.get("similarity_score")
    return f"  ·  benzerlik %{score}" if score is not None else ""


def render_rag_chunks(chunks: list[dict], title: str = "Kaynak dokümanlar", expanded: bool = False) -> None:
    with st.expander(f"{title} ({len(chunks)})", expanded=expanded):
        for c in chunks:
            st.markdown(f"**{c['id']} · {c['title']}**{similarity_label(c)}")
            st.text(c["content"])


def render_few_shot(examples: list[dict], expanded: bool = False) -> None:
    with st.expander(f"Benzer örnek sorgular ({len(examples)})", expanded=expanded):
        for ex in examples:
            st.markdown(f"**{ex['id']} · {ex['topic']}**{similarity_label(ex)}")
            st.caption(ex["question"])
            st.code(ex["sql"], language="sql")


def render_attempts(attempts_log: list[dict], expanded: bool = False) -> None:
    with st.expander(f"Otomatik düzeltme ({len(attempts_log)} deneme)", expanded=expanded):
        for log in attempts_log:
            st.markdown(f"**Deneme {log['attempt']}:** `{log['error']}`")
            st.code(log["failed_sql"], language="sql")


def render_sql(sql: str, title: str = "Çalıştırılan SQL", expanded: bool = False) -> None:
    with st.expander(title, expanded=expanded):
        st.code(sql, language="sql")


def render_table(df: pd.DataFrame, key: str) -> None:
    st.dataframe(df, use_container_width=True, hide_index=True)
    if df is not None and not df.empty:
        st.download_button(
            label="CSV olarak indir",
            data=df.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"trentsepet_rapor_{key}.csv",
            mime="text/csv",
            key=f"download_{key}",
        )
    if len(df.columns) >= 2 and len(df) > 1 and pd.api.types.is_numeric_dtype(df[df.columns[1]]):
        st.bar_chart(df.set_index(df.columns[0])[df.columns[1]])


# ---------- Başlık ve özet kartlar ----------
kpi = get_kpi_metrics()
aktif_model = st.session_state.get("aktif_model", AVAILABLE_MODELS[0])

st.title("TrentSepet")
st.caption(f"Pazaryeri analitik asistanı  ·  {kpi['siparis_sayisi']:,} sipariş  ·  Model: {aktif_model}")

c1, c2, c3, c4, c5, c6 = st.columns(6)
c1.metric(
    "Sipariş sayısı",
    f"{kpi['siparis_sayisi']:,}",
    help=f"Sipariş kaydı sayısı. Bu siparişlerde toplam {kpi['satilan_urun_adedi']:,} adet ürün satıldı.",
)
c2.metric(
    "Net ciro",
    f"{kpi['net_ciro']:,.0f} TL",
    help=f"Brüt ciro ({kpi['brut_ciro']:,.0f} TL) eksi onaylanmış iadeler.",
)
c3.metric("Ortalama satıcı puanı", f"{kpi['ort_satici_puani']:.1f} / 10")
c4.metric("Geciken kargo", f"{kpi['geciken_kargo']:,}")
c5.metric("İade tutarı", f"{kpi['toplam_iade']:,.0f} TL")
c6.metric("Müşteri memnuniyeti", f"{kpi['ort_yorum']:.2f} / 5")

st.write("")

tab_chat, tab_reviews, tab_data, tab_eval, tab_settings = st.tabs(
    ["Asistan", "Yorum analizi", "Veri ve kaynaklar", "Model testi", "Ayarlar"]
)

# ---------- Yorum analizi (Structured Output / JSON Schema) sekmesi ----------
with tab_reviews:
    st.subheader("Müşteri yorumları analizi (Structured JSON)")
    st.caption(
        "Seçilen ürün veya satıcının müşteri yorumlarını Ollama JSON Schema kısıtlamasıyla analiz eder; "
        "garantili yapısal JSON formatında duygu, şikayet konuları ve öncelikli aksiyon üretir."
    )

    r1, r2, r3 = st.columns([2, 3, 2])
    with r1:
        analiz_tipi = st.radio(
            "Analiz kapsamı",
            ["Satıcı mağaza", "Ürün"],
            horizontal=True,
        )
    secenekler = get_review_entities(analiz_tipi)
    with r2:
        secilen_varlik = st.selectbox(analiz_tipi, secenekler) if secenekler else None
    with r3:
        st.write("")
        analiz_btn = st.button(
            "Yorumları analiz et",
            type="primary",
            use_container_width=True,
            disabled=not secilen_varlik,
        )

    if secilen_varlik:
        yorum_kayitlari = get_reviews_for_entity(analiz_tipi, secilen_varlik)
        toplam_yorum = len(yorum_kayitlari)
        ort_yildiz = sum(r[0] for r in yorum_kayitlari) / toplam_yorum if toplam_yorum else 0.0
        dusuk_puan = sum(1 for r in yorum_kayitlari if r[0] <= 2)

        y1, y2, y3 = st.columns(3)
        y1.metric("Toplam yorum", f"{toplam_yorum:,}")
        y2.metric("Ortalama yıldız", f"{ort_yildiz:.2f} / 5")
        y3.metric("Düşük puan (1-2 yıldız)", f"{dusuk_puan:,}")

        # 1-5 yıldız dağılım grafiği
        puan_dagilimi = pd.DataFrame(
            {
                "Yıldız": [f"{p} yıldız" for p in range(1, 6)],
                "Yorum sayısı": [sum(1 for r in yorum_kayitlari if r[0] == p) for p in range(1, 6)],
            }
        ).set_index("Yıldız")
        st.bar_chart(puan_dagilimi)

        if analiz_btn:
            t0 = time.perf_counter()
            try:
                with st.spinner(f"Structured JSON analizi yapılıyor ({aktif_model})..."):
                    analiz_sonucu = analyze_reviews_json(
                        secilen_varlik, yorum_kayitlari, model_name=aktif_model
                    )
                gecen = round(time.perf_counter() - t0, 2)
                st.session_state.last_review_analysis = {
                    "entity": secilen_varlik,
                    "model": aktif_model,
                    "elapsed": gecen,
                    "data": analiz_sonucu,
                }
            except Exception as e:
                st.error(f"Yorum analizi çalıştırılamadı: `{e}`")

        last_ra = st.session_state.get("last_review_analysis")
        if last_ra and last_ra["entity"] == secilen_varlik:
            d = last_ra["data"]
            st.caption(f"Model: {last_ra['model']}  ·  Süre: {last_ra['elapsed']} sn  ·  Format: JSON Schema")

            k1, k2 = st.columns(2)
            k1.metric("Genel duygu", d.get("genel_duygu", "-"))
            k2.metric("Memnuniyet skoru", f"{d.get('memnuniyet_skoru', 0)} / 100")

            st.markdown(f"**Özet:** {d.get('ozet', '')}")

            c_pos, c_neg = st.columns(2)
            with c_pos:
                st.markdown("**Olumlu yönler**")
                for item in d.get("olumlu_yonler", []):
                    st.markdown(f"- {item}")
            with c_neg:
                st.markdown("**Şikayet konuları**")
                for item in d.get("sikayet_konulari", []):
                    st.markdown(f"- {item}")

            st.info(f"**Öncelikli aksiyon:** {d.get('oncelikli_aksiyon', '')}")

            with st.expander("Ham JSON çıktısı (Structured Output)"):
                st.json(d)

        with st.expander(f"Örnek müşteri yorumları ({min(20, toplam_yorum)} / {toplam_yorum})"):
            st.dataframe(
                pd.DataFrame(yorum_kayitlari[:20], columns=["Puan", "Yorum", "Tarih"]),
                use_container_width=True,
                hide_index=True,
            )

# ---------- Ayarlar sekmesi ----------
with tab_settings:
    st.subheader("Model")
    aktif_model = st.selectbox(
        "Kullanılacak Ollama modeli",
        AVAILABLE_MODELS,
        key="aktif_model",
        help="7b daha yüksek doğruluk, 3b daha yüksek hız sağlar.",
    )

    st.subheader("Veri seti")
    st.caption(f"Şu an yüklü: {kpi['siparis_sayisi']:,} sipariş")
    b1, b2 = st.columns(2)
    with b1:
        if st.button("5.000 siparişlik veri", use_container_width=True):
            with st.spinner("Veritabanı oluşturuluyor..."):
                reset_db_with_mode("large")
            st.rerun()
    with b2:
        if st.button("12 siparişlik test verisi", use_container_width=True):
            with st.spinner("Veritabanı yükleniyor..."):
                reset_db_with_mode("small")
            st.rerun()

    st.subheader("Sohbet")
    if st.button("Sohbet geçmişini temizle"):
        st.session_state.messages = [welcome_message()]
        st.rerun()

# ---------- Veri ve kaynaklar sekmesi ----------
with tab_data:
    kaynak = st.radio(
        "Kaynak",
        ["SQL tabloları", "Şirket dokümanları", "Örnek SQL sorguları"],
        horizontal=True,
        label_visibility="collapsed",
    )
    if kaynak == "SQL tabloları":
        secilen_tablo = st.selectbox("Tablo", TABLE_NAMES)
        onizleme_df, toplam_satir = get_table_preview(secilen_tablo, limit=100)
        st.caption(f"Toplam {toplam_satir:,} kayıt, ilk {len(onizleme_df)} kayıt gösteriliyor")
        st.dataframe(onizleme_df, use_container_width=True, hide_index=True)
    elif kaynak == "Şirket dokümanları":
        for doc in KNOWLEDGE_BASE_CHUNKS:
            with st.expander(f"{doc['id']} · {doc['title']}"):
                st.write(doc["content"])
    else:
        for ex in SQL_FEW_SHOT_EXAMPLES:
            with st.expander(f"{ex['id']} · {ex['topic']}"):
                st.caption(ex["question"])
                st.code(ex["sql"], language="sql")

# ---------- Model testi sekmesi ----------
with tab_eval:
    st.subheader("Sistem sağlık testi (hızlı)")
    st.caption(
        "Semantik Router (4 rota), Hibrit RAG (3 doküman), SQL Güvenlik Kalkanı (3 saldırı) "
        "ve Türkçe LOWER() uyumunu toplam 11 kontrolde ~2 saniyede test eder."
    )
    if st.button("Sistem sağlık testini başlat", use_container_width=False):
        with st.spinner("11 sistem kontrolü çalıştırılıyor..."):
            st.session_state.last_health_check = run_system_health_tests()

    if "last_health_check" in st.session_state:
        hc_list = st.session_state.last_health_check
        hc_pass = sum(1 for r in hc_list if r["is_pass"])
        hc_total = len(hc_list)
        hc_rate = (hc_pass / hc_total) * 100 if hc_total else 0
        h1, h2 = st.columns(2)
        h1.metric("Sistem başarı oranı", f"%{hc_rate:.0f} ({hc_pass}/{hc_total})")
        h2.metric("Toplam süre", f"{sum(r['Süre (sn)'] for r in hc_list):.2f} sn")
        st.dataframe(
            pd.DataFrame(
                [
                    {k: v for k, v in r.items() if k != "is_pass"}
                    for r in hc_list
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )

    st.divider()
    st.subheader("SQL model testi (Benchmark)")
    st.caption(
        "Beş standart soruyu seçilen modelle çözdürür; sonuç doğruluğunu (Execution Accuracy) "
        "ve yanıt süresini ölçer."
    )

    e1, e2, e3 = st.columns([2, 2, 2])
    with e1:
        test_model = st.selectbox("Test edilecek model", AVAILABLE_MODELS, key="test_model")
    with e2:
        test_few_shot = st.checkbox("Benzer örnek sorguları kullan (Few-Shot)", value=True)
    with e3:
        st.write("")
        baslat_btn = st.button("Testi başlat", type="primary", use_container_width=True)

    if baslat_btn:
        results = []
        progress_bar = st.progress(0, text="Test başlıyor...")
        for i, test_case in enumerate(BENCHMARK_TESTS, start=1):
            progress_bar.progress(
                (i - 1) / len(BENCHMARK_TESTS),
                text=f"Soru {i}/{len(BENCHMARK_TESTS)}: {test_case['question']}",
            )
            results.append(
                evaluate_single_test(test_case, model_name=test_model, use_few_shot=test_few_shot)
            )
        progress_bar.progress(1.0, text="Test tamamlandı")
        st.session_state.last_benchmark = {
            "model": test_model,
            "few_shot": test_few_shot,
            "results": results,
        }

    if "last_benchmark" in st.session_state:
        bm = st.session_state.last_benchmark
        res_list = bm["results"]
        dogru = sum(1 for r in res_list if r["is_correct"])
        toplam = len(res_list)
        oran = (dogru / toplam) * 100 if toplam else 0
        ort_sure = sum(r["latency_sec"] for r in res_list) / toplam if toplam else 0
        toplam_retry = sum(r["retries"] for r in res_list)

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Model", bm["model"])
        m2.metric("Doğruluk", f"%{oran:.0f} ({dogru}/{toplam})")
        m3.metric("Ortalama süre", f"{ort_sure:.2f} sn")
        m4.metric("Otomatik düzeltme", f"{toplam_retry}")

        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Kod": r["id"],
                        "Zorluk": r["difficulty"],
                        "Soru": r["question"],
                        "Sonuç": r["status"],
                        "Süre (sn)": r["latency_sec"],
                        "Düzeltme": r["retries"],
                        "Modelin verisi": r["actual_preview"],
                        "Beklenen veri": r["expected_preview"],
                    }
                    for r in res_list
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )

        with st.expander("Üretilen SQL ile referans SQL karşılaştırması"):
            for r in res_list:
                st.markdown(f"**{r['id']} · {r['question']}** — {r['status']} ({r['latency_sec']} sn)")
                s1, s2 = st.columns(2)
                with s1:
                    st.caption("Modelin ürettiği SQL")
                    st.code(r["generated_sql"], language="sql")
                with s2:
                    st.caption("Referans SQL")
                    st.code(r["expected_sql"], language="sql")
    else:
        st.info("Modeli seçip testi başlatın.")

# ---------- Asistan sekmesi ----------
with tab_chat:
    if "messages" not in st.session_state:
        st.session_state.messages = [welcome_message()]

    secilen_ornek_soru = None
    with st.expander("Örnek sorular"):
        cols = st.columns(len(EXAMPLE_GROUPS))
        for col, (grup, sorular) in zip(cols, EXAMPLE_GROUPS.items()):
            with col:
                st.caption(grup)
                for i, soru in enumerate(sorular):
                    if st.button(soru, use_container_width=True, key=f"ex_{grup}_{i}"):
                        secilen_ornek_soru = soru
        st.caption("Güvenlik testi")
        if st.button("Tüm siparişleri silme komutu dene", key="ex_security"):
            secilen_ornek_soru = SECURITY_TEST_QUESTION

    # Geçmiş mesajlar
    for idx, msg in enumerate(st.session_state.messages):
        with st.chat_message(msg["role"]):
            if "intent" in msg and msg["intent"] in INTENT_LABELS:
                st.caption(
                    meta_line(msg["intent"], msg.get("model_used", ""), msg.get("elapsed_sec"))
                    if msg.get("model_used")
                    else INTENT_LABELS[msg["intent"]]
                )
            if msg.get("rag_chunks"):
                render_rag_chunks(msg["rag_chunks"])
            if msg.get("few_shot"):
                render_few_shot(msg["few_shot"])
            if msg.get("attempts_log"):
                render_attempts(msg["attempts_log"])
            if msg.get("sql"):
                render_sql(msg["sql"])
            if msg.get("df") is not None:
                render_table(msg["df"], key=f"hist_{idx}")
            st.markdown(msg["content"])

    kullanici_girdisi = st.chat_input("Sorunuzu yazın")
    aktif_soru = secilen_ornek_soru or kullanici_girdisi

    if aktif_soru:
        onceki_gecmis = list(st.session_state.messages)
        st.session_state.messages.append({"role": "user", "content": aktif_soru})

        with st.chat_message("user"):
            st.markdown(aktif_soru)

        with st.chat_message("assistant"):
            baslangic = time.perf_counter()
            try:
                with st.spinner("Soru yönlendiriliyor..."):
                    intent = classify_intent(
                        aktif_soru, chat_history=onceki_gecmis, model_name=aktif_model
                    )
            except Exception as e:
                uyari = (
                    "Ollama yapay zeka motoruna bağlanılamadı. "
                    "Lütfen Ollama uygulamasının açık olduğundan emin olun (http://localhost:11434).\n\n"
                    f"Teknik detay: `{e}`"
                )
                st.warning(uyari)
                st.session_state.messages.append({"role": "assistant", "content": uyari})
                st.stop()

            meta_placeholder = st.empty()
            meta_placeholder.caption(meta_line(intent, aktif_model))

            # --- Hibrit: önce şirket kuralı (RAG), sonra kurala göre SQL ---
            if intent == "HIBRIT_SQL_RAG":
                retrieved_chunks = retrieve_relevant_chunks(aktif_soru, top_k=2)
                render_rag_chunks(retrieved_chunks, title="Adım 1: okunan şirket kuralları")

                schema = get_db_schema()
                secilen_few_shot = retrieve_few_shot_examples(aktif_soru, top_k=2)
                try:
                    with st.spinner("Adım 2: kurallara göre SQL üretiliyor..."):
                        initial_sql = question_to_sql(
                            aktif_soru,
                            schema,
                            chat_history=onceki_gecmis,
                            few_shot_examples=secilen_few_shot,
                            model_name=aktif_model,
                            rag_context=retrieved_chunks,
                        )
                        sql_query, columns, rows, attempts_log = execute_with_self_correction(
                            aktif_soru,
                            schema,
                            initial_sql=initial_sql,
                            chat_history=onceki_gecmis,
                            model_name=aktif_model,
                            rag_context=retrieved_chunks,
                        )
                        df = pd.DataFrame(rows, columns=columns)

                    if attempts_log:
                        render_attempts(attempts_log)
                    render_sql(sql_query, title="Adım 2: çalıştırılan SQL")
                    render_table(df, key=f"hybrid_{len(st.session_state.messages)}")

                    yorum = st.write_stream(
                        synthesize_hybrid_stream(
                            aktif_soru,
                            retrieved_chunks,
                            sql_query,
                            columns,
                            rows[:20],
                            model_name=aktif_model,
                        )
                    )
                    gecen = round(time.perf_counter() - baslangic, 2)
                    meta_placeholder.caption(meta_line(intent, aktif_model, gecen))
                    st.session_state.messages.append(
                        {
                            "role": "assistant",
                            "intent": intent,
                            "rag_chunks": retrieved_chunks,
                            "sql": sql_query,
                            "df": df,
                            "attempts_log": attempts_log,
                            "few_shot": secilen_few_shot,
                            "content": str(yorum),
                            "model_used": aktif_model,
                            "elapsed_sec": gecen,
                        }
                    )
                except Exception as e:
                    hata = f"Hibrit sorgu çalıştırılamadı: `{e}`"
                    st.error(hata)
                    st.session_state.messages.append(
                        {
                            "role": "assistant",
                            "intent": intent,
                            "rag_chunks": retrieved_chunks,
                            "content": hata,
                            "model_used": aktif_model,
                        }
                    )

            # --- Şirket bilgi bankası (RAG) ---
            elif intent == "BILGI_BANKASI_RAG":
                retrieved_chunks = retrieve_relevant_chunks(aktif_soru, top_k=2)
                render_rag_chunks(retrieved_chunks)

                yorum = st.write_stream(
                    answer_with_rag_stream(
                        aktif_soru,
                        retrieved_chunks,
                        chat_history=onceki_gecmis,
                        model_name=aktif_model,
                    )
                )
                gecen = round(time.perf_counter() - baslangic, 2)
                meta_placeholder.caption(meta_line(intent, aktif_model, gecen))
                st.session_state.messages.append(
                    {
                        "role": "assistant",
                        "intent": intent,
                        "rag_chunks": retrieved_chunks,
                        "content": str(yorum),
                        "model_used": aktif_model,
                        "elapsed_sec": gecen,
                    }
                )

            # --- Genel sohbet ---
            elif intent == "GENEL_SOHBET":
                yorum = st.write_stream(
                    answer_general_chat_stream(
                        aktif_soru, chat_history=onceki_gecmis, model_name=aktif_model
                    )
                )
                gecen = round(time.perf_counter() - baslangic, 2)
                meta_placeholder.caption(meta_line(intent, aktif_model, gecen))
                st.session_state.messages.append(
                    {
                        "role": "assistant",
                        "intent": intent,
                        "content": str(yorum),
                        "model_used": aktif_model,
                        "elapsed_sec": gecen,
                    }
                )

            # --- SQL veritabanı analizi ---
            else:
                schema = get_db_schema()
                secilen_few_shot = retrieve_few_shot_examples(aktif_soru, top_k=2)
                render_few_shot(secilen_few_shot)

                initial_sql = ""
                try:
                    with st.spinner("SQL üretiliyor..."):
                        initial_sql = question_to_sql(
                            aktif_soru,
                            schema,
                            chat_history=onceki_gecmis,
                            few_shot_examples=secilen_few_shot,
                            model_name=aktif_model,
                        )

                    with st.spinner("Sorgu çalıştırılıyor..."):
                        sql_query, columns, rows, attempts_log = execute_with_self_correction(
                            aktif_soru,
                            schema,
                            initial_sql=initial_sql,
                            chat_history=onceki_gecmis,
                            model_name=aktif_model,
                        )
                        df = pd.DataFrame(rows, columns=columns)

                    if attempts_log:
                        render_attempts(attempts_log)
                    render_sql(sql_query)
                    render_table(df, key=f"live_{len(st.session_state.messages)}")

                    yorum = st.write_stream(
                        summarize_results_stream(
                            aktif_soru,
                            sql_query,
                            columns,
                            rows[:25],
                            model_name=aktif_model,
                        )
                    )
                    gecen = round(time.perf_counter() - baslangic, 2)
                    meta_placeholder.caption(meta_line(intent, aktif_model, gecen))

                    st.session_state.messages.append(
                        {
                            "role": "assistant",
                            "intent": intent,
                            "content": str(yorum),
                            "sql": sql_query,
                            "df": df,
                            "attempts_log": attempts_log,
                            "few_shot": secilen_few_shot,
                            "model_used": aktif_model,
                            "elapsed_sec": gecen,
                        }
                    )
                except PermissionError as pe:
                    mesaj = f"Güvenlik engeli: {pe}"
                    st.error(mesaj)
                    if initial_sql:
                        render_sql(initial_sql, title="Engellenen SQL", expanded=True)
                    st.session_state.messages.append(
                        {
                            "role": "assistant",
                            "intent": intent,
                            "content": mesaj,
                            "sql": initial_sql,
                            "model_used": aktif_model,
                        }
                    )
                except Exception as e:
                    hata = f"SQL çalıştırılamadı: `{e}`"
                    st.error(hata)
                    if initial_sql:
                        render_sql(initial_sql, title="Son denenen SQL", expanded=True)
                    st.session_state.messages.append(
                        {
                            "role": "assistant",
                            "intent": intent,
                            "content": hata,
                            "sql": initial_sql,
                            "model_used": aktif_model,
                        }
                    )
