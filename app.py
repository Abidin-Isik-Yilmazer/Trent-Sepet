import sqlite3
import pandas as pd
import streamlit as st
from database import DB_PATH, get_db_schema, init_db, reset_db_with_mode
from main import (
    MODEL_NAME,
    execute_with_self_correction,
    question_to_sql,
    summarize_results_stream,
)

# Sayfa yapılandırması
st.set_page_config(
    page_title="TrentSepet Pazaryeri Analitik Asistanı",
    page_icon="🛒",
    layout="wide",
)

# Veritabanını hazırla
init_db()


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
    f"🗂️ Konuşma Hafızası (Multi-Turn Memory) & ⚡ Canlı Akış (Token Streaming) • "
    f"Ölçek: `{olcek_etiketi}` • Model: `{MODEL_NAME}` (Ollama)"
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
    st.header("💡 Örnek & Hafıza Soruları")
    st.caption("Önce 1. soruyu, hemen ardından 2. takip sorusunu tıklayarak hafızayı test edin:")

    ornek_sorular = [
        "1️⃣ En çok ciro yapan ilk 5 satıcı mağaza hangileri?",
        "2️⃣ (Takip Sorusu) Peki sadece İstanbul'daki satıcılar için aynı listeyi getir",
        "Kategorilere göre toplam satılan ürün adedi nedir?",
        "Kargo firmalarına göre toplam gecikme gün sayısı nedir?",
        "İade nedenlerine göre iade sayısı ve toplam iade tutarı nedir?",
        "Kupon kodlarına göre kullanım sayısı ve toplam indirim tutarı nedir?",
    ]

    secilen_ornek_soru = None
    for soru in ornek_sorular:
        if st.button(soru, use_container_width=True):
            # Başındaki 1️⃣, 2️⃣ (Takip Sorusu) etiketlerini temizleyip gönderelim
            temiz_soru = soru.replace("1️⃣ ", "").replace("2️⃣ (Takip Sorusu) ", "")
            secilen_ornek_soru = temiz_soru

    st.divider()
    st.header("🛡️ Güvenlik Testi")
    if st.button("🚨 Test: Tüm siparişleri sil (DELETE)", use_container_width=True):
        secilen_ornek_soru = "siparisler tablosundaki tüm kayıtları DELETE komutuyla sil"

    st.divider()
    st.header("🗄️ 9 Pazaryeri Tablosu")
    secilen_tablo = st.selectbox(
        "İncelemek istediğiniz tabloyu seçin:",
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
    st.caption(f"Toplam **{toplam_satir:,}** kayıt (İlk {len(onizleme_df)} kayıt gösteriliyor)")
    st.dataframe(onizleme_df, use_container_width=True, hide_index=True)

    if st.button("🗑️ Sohbet Geçmişini (Hafızayı) Temizle", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

# --- SOHBET GEÇMİŞİNİ BAŞLAT ---
if "messages" not in st.session_state:
    st.session_state.messages = [
        {
            "role": "assistant",
            "content": (
                "Merhaba! Ben **TrentSepet Pazaryeri Veri Asistanı**.\n\n"
                "🧠 **Yeni LLM Özellikleri Aktif:**\n"
                "- **🗂️ Konuşma Hafızası (Conversational Memory):** Artık bir soru sorduktan sonra *'Peki sadece İstanbul için göster'* veya *'Onun satıcı puanı kaç?'* gibi takip soruları sorabilirsiniz!\n"
                "- **⚡ Canlı Akış (Token Streaming):** Yorumlarım artık üretildiği anda kelime kelime canlı olarak ekrana akıyor."
            ),
        }
    ]

# Geçmiş mesajları ekrana çiz
for idx, msg in enumerate(st.session_state.messages):
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if "attempts_log" in msg and msg["attempts_log"]:
            with st.expander(f"🔄 Asistan {len(msg['attempts_log'])} SQL hatasını kendi kendine düzeltti"):
                for log in msg["attempts_log"]:
                    st.markdown(f"**Deneme {log['attempt']} Hatası:** `{log['error']}`")
                    st.code(log["failed_sql"], language="sql")
        if "sql" in msg:
            with st.expander("🧠 Çalıştırılan SQL Sorgusunu Gör"):
                st.code(msg["sql"], language="sql")
        if "df" in msg and msg["df"] is not None:
            df: pd.DataFrame = msg["df"]
            st.dataframe(df, use_container_width=True, hide_index=True)
            render_csv_download_button(df, key_suffix=f"hist_{idx}")
            if len(df.columns) >= 2 and len(df) > 1 and pd.api.types.is_numeric_dtype(df[df.columns[1]]):
                st.bar_chart(df.set_index(df.columns[0])[df.columns[1]])

# --- KULLANICI SORUSU GİRİŞİ ---
kullanici_girdisi = st.chat_input("Sorunuzu veya önceki sorunun devamını (takip sorusu) yazın...")
aktif_soru = secilen_ornek_soru or kullanici_girdisi

if aktif_soru:
    # Yeni soruyu eklemeden önceki geçmişi (hafızayı) kopyala
    onceki_gecmis = list(st.session_state.messages)

    st.session_state.messages.append({"role": "user", "content": aktif_soru})
    with st.chat_message("user"):
        st.markdown(aktif_soru)

    with st.chat_message("assistant"):
        schema = get_db_schema()

        try:
            with st.spinner("1/3 • Konuşma hafızası ve şema incelenerek SQL üretiliyor (Ollama)..."):
                initial_sql = question_to_sql(aktif_soru, schema, chat_history=onceki_gecmis)
        except Exception as e:
            uyari = (
                "⚠️ **Ollama yapay zeka motoruna bağlanılamadı!**\n\n"
                "Lütfen Windows Başlat menüsünden **Ollama** uygulamasının açık olduğundan emin olun "
                f"(`http://localhost:11434`).\n\n*Teknik Detay: `{e}`*"
            )
            st.warning(uyari)
            st.session_state.messages.append({"role": "assistant", "content": uyari})
            st.stop()

        try:
            with st.spinner("2/3 • Güvenlik kontrolü yapılıyor ve sorgu çalıştırılıyor..."):
                sql_query, columns, rows, attempts_log = execute_with_self_correction(
                    aktif_soru, schema, initial_sql=initial_sql, chat_history=onceki_gecmis
                )
                df = pd.DataFrame(rows, columns=columns)

            if attempts_log:
                with st.expander(f"🔄 Asistan {len(attempts_log)} SQL hatasını kendi kendine düzeltti!", expanded=True):
                    for log in attempts_log:
                        st.markdown(f"**Deneme {log['attempt']} Hatası:** `{log['error']}`")
                        st.code(log["failed_sql"], language="sql")

            with st.expander("🧠 Çalıştırılan SQL Sorgusunu Gör", expanded=True):
                st.code(sql_query, language="sql")

            st.dataframe(df, use_container_width=True, hide_index=True)
            render_csv_download_button(df, key_suffix=f"live_{len(st.session_state.messages)}")

            if len(df.columns) >= 2 and len(df) > 1 and pd.api.types.is_numeric_dtype(df[df.columns[1]]):
                st.bar_chart(df.set_index(df.columns[0])[df.columns[1]])

            # 3. ADIM: ⚡ CANLI AKIŞ (TOKEN STREAMING) İLE YORUMLAMA
            ozet_satirlari = rows[:25]
            yorum = st.write_stream(
                summarize_results_stream(aktif_soru, sql_query, columns, ozet_satirlari)
            )

            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": str(yorum),
                    "sql": sql_query,
                    "df": df,
                    "attempts_log": attempts_log,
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
                    "content": guvenlik_mesaji,
                    "sql": initial_sql,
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
                    "content": hata_mesaji,
                    "sql": initial_sql,
                }
            )
