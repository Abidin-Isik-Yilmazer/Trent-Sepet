import sqlite3
import pandas as pd
import streamlit as st
from database import DB_PATH, get_db_schema, init_db
from main import (
    MODEL_NAME,
    execute_with_self_correction,
    question_to_sql,
    summarize_results,
)

# Sayfa yapılandırması
st.set_page_config(
    page_title="TrentSepet Pazaryeri Analitik Asistanı",
    page_icon="🛒",
    layout="wide",
)

# Veritabanını hazırla (Seviye 4 - 9 Tablolu Pazaryeri Şeması)
init_db()


def get_kpi_metrics() -> tuple[int, float, float, int, float, float, int, float]:
    """Üstteki özet kartlar (KPI) için temel pazaryeri metriklerini çeker."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        # Sipariş sayısı (kayıt sayısı), satılan ürün adedi (parça) ve brüt ciro
        cursor.execute(
            "SELECT COUNT(*), COALESCE(SUM(adet), 0), COALESCE(SUM(toplam_tutar), 0) FROM siparisler;"
        )
        siparis_sayisi, satilan_urun_adedi, brut_ciro = cursor.fetchone()

        # Net ciro = brüt ciro - SADECE onaylanmış iadeler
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


def get_table_preview(table_name: str) -> pd.DataFrame:
    """Seçilen tablonun içeriğini Pandas DataFrame olarak döndürür."""
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(f"SELECT * FROM {table_name};", conn)


# --- BAŞLIK VE KPI KARTLARI ---
st.title("🛒 TrentSepet E-Ticaret ve Pazaryeri Analitik Asistanı")
st.caption(
    f"Seviye 4 (9 Tablolu Pazaryeri: Satıcılar, Kargo Gecikmeleri, İadeler, Kuponlar, Yorumlar) • "
    f"Model: `{MODEL_NAME}` (Ollama) • Veritabanı: `SQLite`"
)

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

col1, col2, col3, col4, col5, col6 = st.columns(6)
col1.metric(
    "📦 Sipariş Sayısı",
    f"{siparis_sayisi} Sipariş",
    help=f"Sipariş kaydı sayısı. Bu siparişlerde toplam {satilan_urun_adedi} adet ürün satıldı.",
)
col2.metric(
    "💰 Net Ciro",
    f"{toplam_ciro:,.0f} TL",
    help=f"Brüt ciro ({brut_ciro:,.0f} TL) eksi onaylanmış iadeler.",
)
col3.metric("🏪 Ort. Satıcı Puanı", f"{ort_satici_puani:.1f} / 10")
col4.metric("🚚 Geciken Kargo", f"{geciken_kargo_sayisi} Sipariş")
col5.metric("↩️ İade Tutarı", f"{toplam_iade_tutari:,.0f} TL")
col6.metric("⭐ Müşteri Memnuniyeti", f"{ort_yorum_puani:.1f} / 5")

st.divider()

# --- SOL MENÜ (SIDEBAR) ---
with st.sidebar:
    st.header("💡 Pazaryeri Örnek Soruları")
    st.caption("Seviye 4 yeni tablolarını (Kargo, İade, Satıcı, Kupon, Yorum) test edin:")

    ornek_sorular = [
        "En çok hangi kategoriden ürün satıldı?",
        "Kargo firmalarına göre toplam gecikme gün sayısı nedir?",
        "İade nedenlerine göre iade sayısı ve toplam iade tutarı nedir?",
        "Satıcıların puanları ve toplam satış ciroları nedir?",
        "Ürünlere göre ortalama müşteri yorum puanı kaçtır?",
        "Kupon kodlarına göre toplam yapılan indirim tutarı nedir?",
    ]

    secilen_ornek_soru = None
    for soru in ornek_sorular:
        if st.button(soru, use_container_width=True):
            secilen_ornek_soru = soru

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
    st.dataframe(get_table_preview(secilen_tablo), use_container_width=True, hide_index=True)

    if st.button("🗑️ Sohbet Geçmişini Temizle", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

# --- SOHBET GEÇMİŞİNİ BAŞLAT ---
if "messages" not in st.session_state:
    st.session_state.messages = [
        {
            "role": "assistant",
            "content": (
                "Merhaba! Ben **TrentSepet Pazaryeri Veri Asistanı (Seviye 4)**.\n\n"
                "Artık **9 tablolu tam pazaryeri** veritabanına bağlıyım! Bana sadece ürün ve siparişleri değil; "
                "**kargo gecikmelerini, satıcı puanlarını, iade nedenlerini, indirim kuponlarını ve müşteri yorumlarını** da sorabilirsiniz."
            ),
        }
    ]

# Geçmiş mesajları ekrana çiz
for msg in st.session_state.messages:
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
            if len(df.columns) >= 2 and len(df) > 1 and pd.api.types.is_numeric_dtype(df[df.columns[1]]):
                st.bar_chart(df.set_index(df.columns[0])[df.columns[1]])

# --- KULLANICI SORUSU GİRİŞİ ---
kullanici_girdisi = st.chat_input("Pazaryeri veritabanına sormak istediğiniz soruyu yazın...")
aktif_soru = secilen_ornek_soru or kullanici_girdisi

if aktif_soru:
    st.session_state.messages.append({"role": "user", "content": aktif_soru})
    with st.chat_message("user"):
        st.markdown(aktif_soru)

    with st.chat_message("assistant"):
        schema = get_db_schema()

        try:
            with st.spinner("1/3 • Soru 9 tablolu pazaryeri şemasına göre SQL'e çevriliyor (Ollama)..."):
                initial_sql = question_to_sql(aktif_soru, schema)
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
                    aktif_soru, schema, initial_sql=initial_sql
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

            # Eğer tabloda en az 2 sütun varsa ve 2. sütun sayısalsa otomatik grafik çiz
            if len(df.columns) >= 2 and len(df) > 1 and pd.api.types.is_numeric_dtype(df[df.columns[1]]):
                st.bar_chart(df.set_index(df.columns[0])[df.columns[1]])

            with st.spinner("3/3 • Sonuçlar Türkçe olarak yorumlanıyor..."):
                yorum = summarize_results(aktif_soru, sql_query, columns, rows)

            st.markdown(yorum)

            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": yorum,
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
