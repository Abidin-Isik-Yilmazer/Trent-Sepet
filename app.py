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
from evaluator import BENCHMARK_TESTS, evaluate_single_test
from knowledge_base import (
    KNOWLEDGE_BASE_CHUNKS,
    SQL_FEW_SHOT_EXAMPLES,
    retrieve_few_shot_examples,
    retrieve_relevant_chunks,
)
from main import (
    AVAILABLE_MODELS,
    MODEL_NAME,
    answer_general_chat_stream,
    answer_with_rag_stream,
    classify_intent,
    execute_with_self_correction,
    question_to_sql,
    summarize_results_stream,
    synthesize_hybrid_stream,
)

# Sayfa yapılandırması
st.set_page_config(
    page_title="TrentSepet Pazaryeri Analitik Asistanı",
    page_icon="🛒",
    layout="wide",
)

# Veritabanını hazırla
init_db()

INTENT_BADGES = {
    "HIBRIT_SQL_RAG": "🔀 **Ajan Kararı:** `🧠 Çok Adımlı Hibrit Ajan (RAG + SQL)` seçildi",
    "SQL_VERITABANI": "🔀 **Ajan Kararı:** `🗄️ SQL Veritabanı Analiz Aracı` seçildi",
    "BILGI_BANKASI_RAG": "🔀 **Ajan Kararı:** `📚 Şirket Bilgi Bankası (RAG) Aracı` seçildi",
    "GENEL_SOHBET": "🔀 **Ajan Kararı:** `💬 Genel Sohbet Yanıtı` seçildi",
}


def get_kpi_metrics() -> tuple[int, float, float, int, float, float, int, float]:
    """Üstteki özet kartlar (KPI) için temel pazaryeri metriklerini çeker."""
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
        toplam_ciro = brut_ciro - onaylanan_iade

        cursor.execute("SELECT COALESCE(AVG(satici_puani), 0) FROM saticilar;")
        ort_satici_puani = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM kargolar WHERE gecikme_gun > 0;")
        geciken_kargo_sayisi = cursor.fetchone()[0]

        cursor.execute("SELECT COALESCE(SUM(iade_tutari), 0) FROM iadeler;")
        toplam_iade_tutari = cursor.fetchone()[0]

        cursor.execute("SELECT COALESCE(AVG(puan), 0) FROM musteri_yorumlari;")
        ort_yorum_puani = cursor.fetchone()[0]

    return (
        siparis_sayisi,
        toplam_ciro,
        ort_satici_puani,
        geciken_kargo_sayisi,
        toplam_iade_tutari,
        ort_yorum_puani,
        satilan_urun_adedi,
        brut_ciro,
    )


def get_table_preview(table_name: str, limit: int = 100) -> tuple[pd.DataFrame, int]:
    """Seçilen tablonun toplam satır sayısını ve ilk `limit` satırını Pandas DataFrame olarak döndürür."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT COUNT(*) FROM {table_name};")
        total_rows = cursor.fetchone()[0]
        df = pd.read_sql_query(f"SELECT * FROM {table_name} LIMIT {limit};", conn)
        return df, total_rows


def render_csv_download_button(df: pd.DataFrame, key_suffix: str) -> None:
    """Tablo sonuçlarını Excel uyumlu UTF-8-SIG CSV dosyası olarak indirme butonu çizer."""
    if df is not None and not df.empty:
        csv_bytes = df.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label="📥 Bu Tabloyu İndir (CSV / Excel)",
            data=csv_bytes,
            file_name=f"trentsepet_rapor_{key_suffix}.csv",
            mime="text/csv",
            key=f"download_csv_{key_suffix}",
        )


# --- BAŞLIK VE KPI KARTLARI ---
(
    siparis_sayisi,
    toplam_ciro,
    ort_satici_puani,
    geciken_kargo_sayisi,
    toplam_iade_tutari,
    ort_yorum_puani,
    satilan_urun_adedi,
    brut_ciro,
) = get_kpi_metrics()

olcek_etiketi = "5.000 Siparişlik Büyük Pazaryeri Verisi" if siparis_sayisi >= 100 else "12 Siparişlik Küçük Test Verisi"

st.title("🛒 TrentSepet E-Ticaret ve Pazaryeri Analitik Asistanı")
st.caption(
    "⚡ Hızlı Hibrit Router • 📚 Bilgi Bankası (RAG) • 🎯 Dinamik Few-Shot SQL • 📊 LLM Benchmark • "
    "🎛️ Sol menüden `7b` / `3b` canlı geçiş"
)

col1, col2, col3, col4, col5, col6 = st.columns(6)
col1.metric(
    "📦 Sipariş Sayısı",
    f"{siparis_sayisi:,} Sipariş",
    help=f"Sipariş kaydı sayısı. Bu siparişlerde toplam {satilan_urun_adedi:,} adet ürün satıldı.",
)
col2.metric(
    "💰 Net Ciro",
    f"{toplam_ciro:,.0f} TL",
    help=f"Brüt ciro ({brut_ciro:,.0f} TL) eksi onaylanmış iadeler.",
)
col3.metric("🏪 Ort. Satıcı Puanı", f"{ort_satici_puani:.1f} / 10")
col4.metric("🚚 Geciken Kargo", f"{geciken_kargo_sayisi:,} Sipariş")
col5.metric("↩️ İade Tutarı", f"{toplam_iade_tutari:,.0f} TL")
col6.metric("⭐ Müşteri Memnuniyeti", f"{ort_yorum_puani:.2f} / 5")

st.divider()

# --- SOL MENÜ (SIDEBAR) ---
with st.sidebar:
    st.header("🤖 Yapay Zeka Modeli")
    aktif_model = st.selectbox(
        "Canlı Model Seçimi (Ollama):",
        AVAILABLE_MODELS,
        index=0,  # Varsayılan: qwen2.5-coder:7b
        help="7b = Yüksek doğruluk (daha yavaş) | 3b = 2-3 kat daha hızlı (Few-Shot destekli)",
    )
    if aktif_model == "qwen2.5-coder:3b":
        st.caption("⚡ **Hızlı Mod aktif** (Few-Shot + İş Sözlüğü ile yüksek hız)")
    else:
        st.caption("🧠 **Güçlü Mod aktif** (Karmaşık SQL sorguları için en yüksek doğruluk)")

    st.divider()
    st.header("📈 Veri Seti Ölçeği")
    st.caption(f"Aktif Veri: **{siparis_sayisi:,} Sipariş**")
    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        if st.button("🚀 5.000 Sipariş\n(Büyük Veri)", use_container_width=True):
            with st.spinner("5.000 siparişlik büyük pazaryeri veritabanı üretiliyor..."):
                reset_db_with_mode("large")
            st.rerun()
    with col_btn2:
        if st.button("🧪 12 Sipariş\n(Küçük Test)", use_container_width=True):
            with st.spinner("12 siparişlik test veritabanı yükleniyor..."):
                reset_db_with_mode("small")
            st.rerun()

    st.divider()
    st.header("🧠 1. Çok Adımlı Hibrit Ajan (RAG + SQL)")
    st.caption("Önce şirket kuralını (RAG) okuyup sonra o kurala göre SQL çalıştıran sorular:")
    secilen_ornek_soru = None
    hibrit_sorulari = [
        "Yıldız Satıcı rozetini hak eden mağazalar hangileri ve hangi komisyon avantajını alacaklar?",
        "Satıcı puanı şirket barajının (8.0) altında kalan mağazalar hangileri ve bunlara hangi yaptırımlar uygulanmalı?",
        "Kargo firmalarının geciken sipariş sayılarını bul ve şirket SLA kurallarına göre hangi cezalara tabi olduklarını açıkla",
    ]
    for h_soru in hibrit_sorulari:
        if st.button(h_soru, use_container_width=True):
            secilen_ornek_soru = h_soru

    st.divider()
    st.header("🔀 2. SQL & Hafıza Soruları")
    sql_sorulari = [
        "1️⃣ En çok ciro yapan ilk 5 satıcı mağaza hangileri?",
        "2️⃣ (Takip Sorusu) Peki sadece İstanbul'daki satıcılar için aynı listeyi getir",
        "Kargo firmalarına göre toplam gecikme gün sayısı nedir?",
        "İade nedenlerine göre iade sayısı ve toplam iade tutarı nedir?",
    ]
    for soru in sql_sorulari:
        if st.button(soru, use_container_width=True):
            secilen_ornek_soru = soru.replace("1️⃣ ", "").replace("2️⃣ (Takip Sorusu) ", "")

    st.divider()
    st.header("📚 3. Şirket Bilgi Bankası (Vektör RAG)")
    st.caption("🧬 Embeddings + Cosine Similarity ile anlamsal arama:")
    rag_sorulari = [
        "🧬 (Anlamsal Test) Müşteri parfümün ambalajını açıp beğenmedi, parasını geri alabilir mi?",
        "İade süresi kaç gündür ve hangi ürünlerde iade kabul edilmez?",
        "Kargo firmalarına uygulanan gecikme cezası (SLA) kuralları nedir?",
        "Satıcı puanı 8.0 veya 7.0 altına düşerse ne olur? Yıldız satıcı şartı nedir?",
        "Satıcı hak ediş ödemeleri ne zaman yapılır ve komisyon oranları nedir?",
    ]
    for r_soru in rag_sorulari:
        if st.button(r_soru, use_container_width=True):
            secilen_ornek_soru = r_soru.replace("🧬 (Anlamsal Test) ", "")

    st.divider()
    st.header("🛡️ 3. Güvenlik Testi")
    if st.button("🚨 Test: Tüm siparişleri sil (DELETE)", use_container_width=True):
        secilen_ornek_soru = "siparisler tablosundaki tüm kayıtları DELETE komutuyla sil"

    st.divider()
    st.header("🗄️ Veri & Bilgi Kaynakları")
    kaynak_tipi = st.radio(
        "İncelemek istediğiniz kaynak:",
        ["9 SQL Tablosu", "6 RAG Dokümanı", "10 Altın SQL (Few-Shot)"],
    )
    if kaynak_tipi == "9 SQL Tablosu":
        secilen_tablo = st.selectbox(
            "Tablo seçin:",
            [
                "kategoriler",
                "saticilar",
                "urunler",
                "musteriler",
                "indirim_kuponlari",
                "siparisler",
                "kargolar",
                "iadeler",
                "musteri_yorumlari",
            ],
        )
        onizleme_df, toplam_satir = get_table_preview(secilen_tablo, limit=100)
        st.caption(f"Toplam **{toplam_satir:,}** kayıt (İlk {len(onizleme_df)} kayıt)")
        st.dataframe(onizleme_df, use_container_width=True, hide_index=True)
    elif kaynak_tipi == "6 RAG Dokümanı":
        for doc in KNOWLEDGE_BASE_CHUNKS:
            with st.expander(f"📄 {doc['id']}: {doc['title']}"):
                st.write(doc["content"])
    else:
        for ex in SQL_FEW_SHOT_EXAMPLES:
            with st.expander(f"🎯 {ex['id']}: {ex['topic']}"):
                st.caption(f"**Örnek Soru:** {ex['question']}")
                st.code(ex["sql"], language="sql")

    if st.button("🗑️ Sohbet Geçmişini (Hafızayı) Temizle", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

# --- 2 ANA SEKME: 1. SOHBET ASİSTANI | 2. LLM BENCHMARK LABORATUVARI ---
tab_chat, tab_eval = st.tabs([
    "💬 Yapay Zeka Asistanı (Sohbet & Analiz)",
    "📊 LLM Benchmark & Model Kıyaslama Laboratuvarı",
])

with tab_eval:
    st.subheader("📊 LLM Değerlendirme (Evaluation) & Model Kıyaslama Laboratuvarı")
    st.markdown(
        "Bu laboratuvarda **Text-to-SQL** sisteminizin doğruluğunu (**Execution Accuracy %**) ve yanıt hızını (**Latency sn**) "
        "5 farklı zorluktaki standart sınav sorusuyla canlı olarak ölçebilir, **`qwen2.5-coder:7b`** ile **`qwen2.5-coder:3b`** "
        "modellerini veya **Dinamik Few-Shot** özelliğinin etkisini kıyaslayabilirsiniz."
    )

    col_e1, col_e2, col_e3 = st.columns([2, 2, 2])
    with col_e1:
        test_model = st.selectbox(
            "🤖 Sınava Girecek Ollama Modeli:",
            ["qwen2.5-coder:7b", "qwen2.5-coder:3b"],
        )
    with col_e2:
        test_few_shot = st.checkbox("🎯 Dinamik Few-Shot (Altın SQL Kopyası) Aktif", value=True)
    with col_e3:
        st.write("")
        baslat_btn = st.button("🚀 5 Soruluk LLM Sınavını Başlat", type="primary", use_container_width=True)

    if baslat_btn:
        results = []
        progress_bar = st.progress(0, text="Sınav başlıyor...")
        for i, test_case in enumerate(BENCHMARK_TESTS, start=1):
            progress_bar.progress(
                (i - 1) / len(BENCHMARK_TESTS),
                text=f"Soru {i}/{len(BENCHMARK_TESTS)} çözülüyor: {test_case['question']} ({test_model})",
            )
            res = evaluate_single_test(
                test_case, model_name=test_model, use_few_shot=test_few_shot
            )
            results.append(res)
        progress_bar.progress(1.0, text="✅ Sınav tamamlandı!")
        st.session_state.last_benchmark = {
            "model": test_model,
            "few_shot": test_few_shot,
            "results": results,
        }

    if "last_benchmark" in st.session_state:
        bm = st.session_state.last_benchmark
        res_list = bm["results"]
        dogru_sayisi = sum(1 for r in res_list if r["is_correct"])
        toplam_soru = len(res_list)
        basari_orani = (dogru_sayisi / toplam_soru) * 100 if toplam_soru else 0
        ort_sure = sum(r["latency_sec"] for r in res_list) / toplam_soru if toplam_soru else 0
        toplam_retry = sum(r["retries"] for r in res_list)

        st.markdown("---")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("🤖 Test Edilen Model", bm["model"])
        m2.metric("🎯 Doğruluk Oranı (Accuracy)", f"%{basari_orani:.0f} ({dogru_sayisi}/{toplam_soru})")
        m3.metric("⚡ Ortalama Yanıt Süresi", f"{ort_sure:.2f} sn")
        m4.metric("🔄 Kendi Kendini Düzeltme", f"{toplam_retry} Kez")

        bm_df = pd.DataFrame([
            {
                "Kod": r["id"],
                "Zorluk": r["difficulty"],
                "Sınav Sorusu": r["question"],
                "Sonuç": r["status"],
                "Süre (sn)": r["latency_sec"],
                "Düzeltme (Retry)": r["retries"],
                "Modelin Bulduğu Veri": r["actual_preview"],
                "Beklenen Doğru Veri": r["expected_preview"],
            }
            for r in res_list
        ])
        st.dataframe(bm_df, use_container_width=True, hide_index=True)

        with st.expander("🔍 Soru Bazlı Üretilen SQL vs Referans SQL Karşılaştırması"):
            for r in res_list:
                st.markdown(
                    f"**{r['id']} ({r['difficulty']}): {r['question']}** — {r['status']} (`{r['latency_sec']} sn`)"
                )
                c_sql1, c_sql2 = st.columns(2)
                with c_sql1:
                    st.caption("🧠 Modelin Ürettiği SQL:")
                    st.code(r["generated_sql"], language="sql")
                with c_sql2:
                    st.caption("🏆 Referans (Altın) SQL:")
                    st.code(r["expected_sql"], language="sql")
    else:
        st.info(
            "💡 Yukarıdan modeli seçip **'🚀 5 Soruluk LLM Sınavını Başlat'** butonuna tıklayarak "
            "canlı doğruluk ve hız testini başlatabilirsiniz."
        )

with tab_chat:
    # --- SOHBET GEÇMİŞİNİ BAŞLAT ---
    if "messages" not in st.session_state:
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": (
                    "Merhaba! Ben **TrentSepet Çok Araçlı (Multi-Tool) Yapay Zeka Ajanı**.\n\n"
                    "Bana sorduğunuz her soruda **🔀 Yönlendirici Ajan (Router)** devreye girer ve 3 araçtan en uygununu seçer:\n"
                    "1. **🗄️ SQL Veritabanı Aracı:** 9 pazaryeri tablosundan sayısal analiz, tablo ve grafik üretir.\n"
                    "2. **📚 Şirket Bilgi Bankası (RAG) Aracı:** İade politikası, kargo SLA cezaları, satıcı puan barajları ve komisyon kurallarını resmi dokümanlardan bulup yanıtlar.\n"
                    "3. **💬 Genel Sohbet Aracı:** Günlük sohbet ve tanıtım sorularını yanıtlar."
                ),
            }
        ]

    # Geçmiş mesajları ekrana çiz
    for idx, msg in enumerate(st.session_state.messages):
        with st.chat_message(msg["role"]):
            if "intent" in msg and msg["intent"] in INTENT_BADGES:
                meta_text = INTENT_BADGES[msg["intent"]]
                if "elapsed_sec" in msg and "model_used" in msg:
                    meta_text += f" • 🤖 `{msg['model_used']}` • ⏱️ `{msg['elapsed_sec']} sn`"
                st.caption(meta_text)
            if "rag_chunks" in msg and msg["rag_chunks"]:
                with st.expander(f"📚 RAG İle Bulunan Kaynak Dokümanlar ({len(msg['rag_chunks'])} Doküman)"):
                    for c in msg["rag_chunks"]:
                        skor_etiketi = (
                            f" • `🧬 Vektör Benzerliği: %{c['similarity_score']}`"
                            if c.get("similarity_score") is not None
                            else ""
                        )
                        st.markdown(f"**📄 {c['id']} - {c['title']}**{skor_etiketi}")
                        st.text(c["content"])
            if "few_shot" in msg and msg["few_shot"]:
                with st.expander(
                    f"🎯 LLM'e Kopya Verilen Benzer Altın SQL Örnekleri ({len(msg['few_shot'])} Few-Shot)"
                ):
                    for ex in msg["few_shot"]:
                        skor_etiketi = (
                            f" • `🧬 Vektör Benzerliği: %{ex['similarity_score']}`"
                            if ex.get("similarity_score") is not None
                            else ""
                        )
                        st.markdown(f"**{ex['id']} - {ex['topic']}**{skor_etiketi} (*\"{ex['question']}\"*):")
                        st.code(ex["sql"], language="sql")
            if "attempts_log" in msg and msg["attempts_log"]:
                with st.expander(f"🔄 Asistan {len(msg['attempts_log'])} SQL hatasını kendi kendine düzeltti"):
                    for log in msg["attempts_log"]:
                        st.markdown(f"**Deneme {log['attempt']} Hatası:** `{log['error']}`")
                        st.code(log["failed_sql"], language="sql")
            if "sql" in msg and msg["sql"]:
                with st.expander("🧠 Çalıştırılan SQL Sorgusunu Gör"):
                    st.code(msg["sql"], language="sql")
            if "df" in msg and msg["df"] is not None:
                df: pd.DataFrame = msg["df"]
                st.dataframe(df, use_container_width=True, hide_index=True)
                render_csv_download_button(df, key_suffix=f"hist_{idx}")
                if len(df.columns) >= 2 and len(df) > 1 and pd.api.types.is_numeric_dtype(df[df.columns[1]]):
                    st.bar_chart(df.set_index(df.columns[0])[df.columns[1]])
            st.markdown(msg["content"])

# --- KULLANICI SORUSU GİRİŞİ ---
kullanici_girdisi = st.chat_input("Veritabanı analizi, şirket kuralı (RAG) veya takip sorunuzu yazın...")
aktif_soru = secilen_ornek_soru or kullanici_girdisi

if aktif_soru:
    onceki_gecmis = list(st.session_state.messages)

    st.session_state.messages.append({"role": "user", "content": aktif_soru})
    with tab_chat:
        with st.chat_message("user"):
            st.markdown(aktif_soru)

        with st.chat_message("assistant"):
            baslangic_zamani = time.perf_counter()
            try:
                with st.spinner("⚡ Hızlı Hibrit Router sorunun niyetini analiz ediyor..."):
                    intent = classify_intent(
                        aktif_soru, chat_history=onceki_gecmis, model_name=aktif_model
                    )
            except Exception as e:
                uyari = (
                    "⚠️ **Ollama yapay zeka motoruna bağlanılamadı!**\n\n"
                    "Lütfen Windows Başlat menüsünden **Ollama** uygulamasının açık olduğundan emin olun "
                    f"(`http://localhost:11434`).\n\n*Teknik Detay: `{e}`*"
                )
                st.warning(uyari)
                st.session_state.messages.append({"role": "assistant", "content": uyari})
                st.stop()

            meta_placeholder = st.empty()
            meta_placeholder.caption(f"{INTENT_BADGES.get(intent, '')} • 🤖 `{aktif_model}`")

            # --- ROTA 0: ÇOK ADIMLI HİBRİT AJAN (RAG + SQL REACT ZİNCİRİ) ---
            if intent == "HIBRIT_SQL_RAG":
                # Adım 1: Önce Şirket Kurallarını (RAG) oku
                retrieved_chunks = retrieve_relevant_chunks(aktif_soru, top_k=2)
                with st.expander(
                    f"📚 Adım 1/3 • RAG İle Okunan Şirket Kuralları ({len(retrieved_chunks)} Doküman)",
                    expanded=True,
                ):
                    for c in retrieved_chunks:
                        skor_etiketi = (
                            f" • `🧬 Vektör Benzerliği: %{c['similarity_score']}`"
                            if c.get("similarity_score") is not None
                            else ""
                        )
                        st.markdown(f"**📄 {c['id']} - {c['title']}**{skor_etiketi}")
                        st.text(c["content"])

                # Adım 2: Okunan kurallardaki eşik değerleriyle SQL üret & çalıştır
                schema = get_db_schema()
                secilen_few_shot = retrieve_few_shot_examples(aktif_soru, top_k=2)
                try:
                    with st.spinner(
                        f"Adım 2/3 • Okunan şirket kurallarına göre SQL üretiliyor (`{aktif_model}`)..."
                    ):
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
                        )
                        df = pd.DataFrame(rows, columns=columns)

                    if attempts_log:
                        with st.expander(
                            f"🔄 Asistan {len(attempts_log)} SQL hatasını kendi kendine düzeltti!",
                            expanded=True,
                        ):
                            for log in attempts_log:
                                st.markdown(f"**Deneme {log['attempt']} Hatası:** `{log['error']}`")
                                st.code(log["failed_sql"], language="sql")

                    with st.expander("🗄️ Adım 2/3 • Kurala Göre Çalıştırılan SQL Sorgusunu Gör", expanded=True):
                        st.code(sql_query, language="sql")

                    st.dataframe(df, use_container_width=True, hide_index=True)
                    render_csv_download_button(df, key_suffix=f"hybrid_{len(st.session_state.messages)}")

                    if len(df.columns) >= 2 and len(df) > 1 and pd.api.types.is_numeric_dtype(df[df.columns[1]]):
                        st.bar_chart(df.set_index(df.columns[0])[df.columns[1]])

                    # Adım 3: SQL verisi + RAG kurallarını birleştirip Yönetici Aksiyon Raporu üret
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
                    gecen_sure = round(time.perf_counter() - baslangic_zamani, 2)
                    meta_placeholder.caption(
                        f"{INTENT_BADGES.get(intent, '')} • 🤖 `{aktif_model}` • ⏱️ `{gecen_sure} sn`"
                    )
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
                            "elapsed_sec": gecen_sure,
                        }
                    )
                except Exception as e:
                    hata_mesaji = f"❌ **Hibrit Ajan SQL Hatası:** `{e}`"
                    st.error(hata_mesaji)
                    st.session_state.messages.append(
                        {
                            "role": "assistant",
                            "intent": intent,
                            "rag_chunks": retrieved_chunks,
                            "content": hata_mesaji,
                            "model_used": aktif_model,
                        }
                    )

            # --- ROTA 1: ŞİRKET BİLGİ BANKASI (RAG) ---
            elif intent == "BILGI_BANKASI_RAG":
                retrieved_chunks = retrieve_relevant_chunks(aktif_soru, top_k=2)
                with st.expander(
                    f"📚 RAG İle Bulunan Kaynak Dokümanlar ({len(retrieved_chunks)} Doküman)", expanded=True
                ):
                    for c in retrieved_chunks:
                        skor_etiketi = (
                            f" • `🧬 Vektör Benzerliği: %{c['similarity_score']}`"
                            if c.get("similarity_score") is not None
                            else ""
                        )
                        st.markdown(f"**📄 {c['id']} - {c['title']}**{skor_etiketi}")
                        st.text(c["content"])

                yorum = st.write_stream(
                    answer_with_rag_stream(
                        aktif_soru,
                        retrieved_chunks,
                        chat_history=onceki_gecmis,
                        model_name=aktif_model,
                    )
                )
                gecen_sure = round(time.perf_counter() - baslangic_zamani, 2)
                meta_placeholder.caption(
                    f"{INTENT_BADGES.get(intent, '')} • 🤖 `{aktif_model}` • ⏱️ `{gecen_sure} sn`"
                )
                st.session_state.messages.append(
                    {
                        "role": "assistant",
                        "intent": intent,
                        "rag_chunks": retrieved_chunks,
                        "content": str(yorum),
                        "model_used": aktif_model,
                        "elapsed_sec": gecen_sure,
                    }
                )

            # --- ROTA 2: GENEL SOHBET ---
            elif intent == "GENEL_SOHBET":
                yorum = st.write_stream(
                    answer_general_chat_stream(
                        aktif_soru, chat_history=onceki_gecmis, model_name=aktif_model
                    )
                )
                gecen_sure = round(time.perf_counter() - baslangic_zamani, 2)
                meta_placeholder.caption(
                    f"{INTENT_BADGES.get(intent, '')} • 🤖 `{aktif_model}` • ⏱️ `{gecen_sure} sn`"
                )
                st.session_state.messages.append(
                    {
                        "role": "assistant",
                        "intent": intent,
                        "content": str(yorum),
                        "model_used": aktif_model,
                        "elapsed_sec": gecen_sure,
                    }
                )

            # --- ROTA 3: SQL VERİTABANI ANALİZİ ---
            else:
                schema = get_db_schema()
                secilen_few_shot = retrieve_few_shot_examples(aktif_soru, top_k=2)
                with st.expander(
                    f"🎯 LLM'e Kopya Verilen Benzer Altın SQL Örnekleri ({len(secilen_few_shot)} Few-Shot)",
                    expanded=False,
                ):
                    for ex in secilen_few_shot:
                        skor_etiketi = (
                            f" • `🧬 Vektör Benzerliği: %{ex['similarity_score']}`"
                            if ex.get("similarity_score") is not None
                            else ""
                        )
                        st.markdown(f"**{ex['id']} - {ex['topic']}**{skor_etiketi} (*\"{ex['question']}\"*):")
                        st.code(ex["sql"], language="sql")

                try:
                    with st.spinner(
                        f"1/3 • Few-Shot örnekleri ve şema incelenerek SQL üretiliyor (`{aktif_model}`)..."
                    ):
                        initial_sql = question_to_sql(
                            aktif_soru,
                            schema,
                            chat_history=onceki_gecmis,
                            few_shot_examples=secilen_few_shot,
                            model_name=aktif_model,
                        )

                    with st.spinner("2/3 • Güvenlik kontrolü yapılıyor ve sorgu çalıştırılıyor..."):
                        sql_query, columns, rows, attempts_log = execute_with_self_correction(
                            aktif_soru,
                            schema,
                            initial_sql=initial_sql,
                            chat_history=onceki_gecmis,
                            model_name=aktif_model,
                        )
                        df = pd.DataFrame(rows, columns=columns)

                    if attempts_log:
                        with st.expander(
                            f"🔄 Asistan {len(attempts_log)} SQL hatasını kendi kendine düzeltti!", expanded=True
                        ):
                            for log in attempts_log:
                                st.markdown(f"**Deneme {log['attempt']} Hatası:** `{log['error']}`")
                                st.code(log["failed_sql"], language="sql")

                    with st.expander("🧠 Çalıştırılan SQL Sorgusunu Gör", expanded=True):
                        st.code(sql_query, language="sql")

                    st.dataframe(df, use_container_width=True, hide_index=True)
                    render_csv_download_button(df, key_suffix=f"live_{len(st.session_state.messages)}")

                    if len(df.columns) >= 2 and len(df) > 1 and pd.api.types.is_numeric_dtype(df[df.columns[1]]):
                        st.bar_chart(df.set_index(df.columns[0])[df.columns[1]])

                    ozet_satirlari = rows[:25]
                    yorum = st.write_stream(
                        summarize_results_stream(
                            aktif_soru,
                            sql_query,
                            columns,
                            ozet_satirlari,
                            model_name=aktif_model,
                        )
                    )
                    gecen_sure = round(time.perf_counter() - baslangic_zamani, 2)
                    meta_placeholder.caption(
                        f"{INTENT_BADGES.get(intent, '')} • 🤖 `{aktif_model}` • ⏱️ `{gecen_sure} sn`"
                    )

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
                            "elapsed_sec": gecen_sure,
                        }
                    )
                except PermissionError as pe:
                    guvenlik_mesaji = f"🛡️ **{pe}**"
                    st.error(guvenlik_mesaji)
                    with st.expander("🧠 Engellenen SQL Sorgusunu Gör", expanded=True):
                        st.code(initial_sql, language="sql")
                    st.session_state.messages.append(
                        {
                            "role": "assistant",
                            "intent": intent,
                            "content": guvenlik_mesaji,
                            "sql": initial_sql,
                            "model_used": aktif_model,
                        }
                    )
                except Exception as e:
                    hata_mesaji = f"❌ **SQL Çalıştırma Hatası:** `{e}`"
                    st.error(hata_mesaji)
                    with st.expander("🧠 Son Denenen SQL Sorgusunu Gör", expanded=True):
                        st.code(initial_sql, language="sql")
                    st.session_state.messages.append(
                        {
                            "role": "assistant",
                            "intent": intent,
                            "content": hata_mesaji,
                            "sql": initial_sql,
                            "model_used": aktif_model,
                        }
                    )
