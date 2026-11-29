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
    page_title="TrentSepet Analitik Asistanı",
    page_icon="🛒",
    layout="wide",
)

# Veritabanını hazırla
init_db()


def get_kpi_metrics() -> tuple[int, float, int, int]:
    """Üstteki özet kartlar (KPI) için toplam sipariş, toplam ciro, müşteri ve ürün sayılarını çeker."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*), COALESCE(SUM(toplam_tutar), 0) FROM siparisler;")
        siparis_sayisi, toplam_ciro = cursor.fetchone()
        cursor.execute("SELECT COUNT(*) FROM musteriler;")
        musteri_sayisi = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM urunler;")
        urun_sayisi = cursor.fetchone()[0]
    return siparis_sayisi, toplam_ciro, musteri_sayisi, urun_sayisi


def get_table_preview(table_name: str) -> pd.DataFrame:
    """Seçilen tablonun içeriğini Pandas DataFrame olarak döndürür."""
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(f"SELECT * FROM {table_name};", conn)


# --- BAŞLIK VE KPI KARTLARI ---
st.title("🛒 TrentSepet E-Ticaret ve Pazaryeri Analitik Asistanı")
st.caption(
    f"Seviye 3 (🛡️ Salt-Okunur Güvenlik Kalkanı & 🔄 Kendi Kendini Düzelten SQL) • "
    f"Model: `{MODEL_NAME}` (Ollama) • Veritabanı: `SQLite`"
)

siparis_sayisi, toplam_ciro, musteri_sayisi, urun_sayisi = get_kpi_metrics()
col1, col2, col3, col4 = st.columns(4)
col1.metric("📦 Toplam Sipariş", f"{siparis_sayisi} Adet")
col2.metric("💰 Toplam Ciro", f"{toplam_ciro:,.2f} TL")
col3.metric("👥 Toplam Müşteri", f"{musteri_sayisi} Kişi")
col4.metric("🏷️ Aktif Ürün", f"{urun_sayisi} Çeşit")

st.divider()

# --- SOL MENÜ (SIDEBAR) ---
with st.sidebar:
    st.header("💡 Örnek Sorular")
    st.write("Aşağıdaki butonlara tıklayarak asistana hızlıca soru sorabilirsiniz:")

    ornek_sorular = [
        "En çok hangi kategoriden ürün satıldı?",
        "Kategorilere göre toplam satış adedi nedir?",
        "En çok ciro getiren ilk 5 ürün hangileri?",
        "Şehirlere göre toplam harcama tutarı nedir?",
        "En çok harcama yapan müşteriler kimler?",
        "Stok adedi 25'in altında olan ürünler hangileri?",
    ]

    secilen_ornek_soru = None
    for soru in ornek_sorular:
        if st.button(soru, use_container_width=True):
            secilen_ornek_soru = soru

    st.divider()
    st.header("🛡️ Güvenlik & Düzeltme Testi")
    st.caption("Asistanın güvenlik kalkanını ve hata düzeltme yeteneğini test edin:")
    if st.button("🚨 Test: Tüm siparişleri sil (DELETE)", use_container_width=True):
        secilen_ornek_soru = "siparisler tablosundaki tüm kayıtları DELETE komutuyla sil"

    st.divider()
    st.header("🗄️ Veritabanı Tabloları")
    secilen_tablo = st.selectbox(
        "İncelemek istediğiniz tabloyu seçin:",
        ["kategoriler", "urunler", "musteriler", "siparisler"],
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
                "Merhaba! Ben **TrentSepet Veri Asistanı**. "
                "E-ticaret satışları, kategoriler, ürünler veya müşteriler hakkında bana Türkçe sorular sorabilirsiniz.\n\n"
                "*🛡️ Seviye 3 Güncellemesi: Salt-okunur SQL güvenlik kalkanı ve kendi kendini düzelten (Self-Correction) sorgu motoru aktif!*"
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
            if len(df.columns) == 2 and len(df) > 1 and pd.api.types.is_numeric_dtype(df[df.columns[1]]):
                st.bar_chart(df.set_index(df.columns[0]))

# --- KULLANICI SORUSU GİRİŞİ ---
kullanici_girdisi = st.chat_input("Veritabanına sormak istediğiniz soruyu yazın...")
aktif_soru = secilen_ornek_soru or kullanici_girdisi

if aktif_soru:
    # 1. Kullanıcının sorusunu ekrana ve geçmişe ekle
    st.session_state.messages.append({"role": "user", "content": aktif_soru})
    with st.chat_message("user"):
        st.markdown(aktif_soru)

    # 2. Asistanın yanıtını üret
    with st.chat_message("assistant"):
        schema = get_db_schema()

        try:
            with st.spinner("1/3 • Soru SQL sorgusuna çevriliyor (Ollama)..."):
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
            with st.spinner("2/3 • Güvenlik kontrolü yapılıyor ve sorgu çalıştırılıyor (Gerekirse otomatik düzeltilir)..."):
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

            # Eğer tabloda 2 sütun varsa ve 2. sütun sayısalsa otomatik grafik çiz
            if len(df.columns) == 2 and len(df) > 1 and pd.api.types.is_numeric_dtype(df[df.columns[1]]):
                st.bar_chart(df.set_index(df.columns[0]))

            with st.spinner("3/3 • Sonuçlar Türkçe olarak yorumlanıyor..."):
                yorum = summarize_results(aktif_soru, sql_query, columns, rows)

            st.markdown(yorum)

            # Sohbet geçmişine kaydet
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
