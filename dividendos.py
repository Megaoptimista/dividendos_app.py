import streamlit as st
import yfinance as yf
import pandas as pd
from datetime import datetime
import os
import plotly.express as px

# --- 1. CONFIGURACIÓN DE LA PÁGINA ---
st.set_page_config(
    page_title="Dashboard de Dividendos",
    page_icon="💰",
    layout="wide"
)

# --- 2. CARGA DE TRANSACCIONES DESDE CSV ---
@st.cache_data
def load_transactions_from_csv(file_path):
    if not os.path.exists(file_path):
        st.error(f"Error: No se encuentra el archivo '{file_path}'. Asegúrate de que existe.")
        return pd.DataFrame()
    
    try:
        df_transacciones = pd.read_csv(file_path)
        df_transacciones['Fecha'] = pd.to_datetime(df_transacciones['Fecha']).dt.tz_localize(None)
        return df_transacciones
    except Exception as e:
        st.error(f"Error al leer el archivo CSV: {e}")
        return pd.DataFrame()

transactions_file = 'transacciones.csv'
df_transacciones = load_transactions_from_csv(transactions_file)

# --- 3. FUNCIONES DE CARGA DE DATOS ---

@st.cache_data(ttl=3600) 
def get_exchange_rates():
    st.write("Obteniendo tasas de cambio actualizadas...")
    rates = {'EUR': 1.0} 
    try:
        usdeur = yf.Ticker("USDEUR=X")
        rates['USD'] = usdeur.info['regularMarketPrice']
    except Exception: rates['USD'] = 0.93 
    try:
        gbpeur = yf.Ticker("GBPEUR=X")
        gbp_rate = gbpeur.info['regularMarketPrice']
        rates['GBP'] = gbp_rate 
        pence_rate = gbp_rate / 100.0
        rates['GBX'] = pence_rate 
        rates['GBp'] = pence_rate 
    except Exception:
        rates['GBP'] = 1.18 
        rates['GBX'] = 0.0118 
        rates['GBp'] = 0.0118 
    return rates

@st.cache_data
def load_data(df_transacciones, exchange_rates):
    lista_dividendos = []
    lista_cartera_actual = []
    progress_bar = st.progress(0, text="Iniciando búsqueda de datos...")
    tickers_unicos = df_transacciones['Ticker'].unique()
    total_tickers = len(tickers_unicos)
    today_naive = pd.to_datetime(datetime.now().date()).tz_localize(None)

    if total_tickers == 0:
        progress_bar.empty()
        return pd.DataFrame(), pd.DataFrame()

    for i, ticker in enumerate(tickers_unicos):
        try:
            empresa = yf.Ticker(ticker)
            info = empresa.info
            
            sector = info.get('sector', 'N/A')
            nombre_empresa = info.get('longName', ticker)
            moneda = info.get('currency', 'EUR') 
            tasa_cambio = exchange_rates.get(moneda, 1.0)
            
            dividend_rate = info.get('dividendRate') 
            precio_actual = info.get('regularMarketPrice')
            eps = info.get('trailingEps') 
            per_ratio = info.get('trailingPE') 

            yield_calculado = 0
            if precio_actual is not None and dividend_rate is not None and precio_actual > 0:
                try:
                    dividend_rate_float = float(dividend_rate)
                    precio_actual_float = float(precio_actual)
                    if moneda in ['GBp', 'GBX']:
                        yield_calculado = (dividend_rate_float * 100) / precio_actual_float
                    else:
                        yield_calculado = dividend_rate_float / precio_actual_float
                except (ValueError, TypeError): yield_calculado = 0
            
            payout_calculado = 0
            if eps is not None and dividend_rate is not None and eps > 0:
                try:
                    dividend_rate_for_payout = float(dividend_rate)
                    if moneda in ['GBp', 'GBX']:
                        dividend_rate_for_payout = dividend_rate_for_payout / 100.0 
                    payout_calculado = (dividend_rate_for_payout / float(eps))
                except (ValueError, TypeError): payout_calculado = 0

            ticker_trans = df_transacciones[df_transacciones['Ticker'] == ticker].sort_values(by='Fecha')
            
            # Info para "Cartera Actual"
            trans_hasta_hoy = ticker_trans[ticker_trans['Fecha'] <= today_naive]
            if not trans_hasta_hoy.empty:
                compras = trans_hasta_hoy[trans_hasta_hoy['Tipo'] == 'Compra']['Acciones'].sum()
                ventas = trans_hasta_hoy[trans_hasta_hoy['Tipo'] == 'Venta']['Acciones'].sum()
                num_acciones_actuales = compras - ventas

                if num_acciones_actuales > 0 and precio_actual is not None:
                    valor_mercado_eur = round((num_acciones_actuales * precio_actual) * tasa_cambio, 2)
                    lista_cartera_actual.append({
                        'Ticker': ticker, 'Nombre': nombre_empresa, 'Sector': sector,
                        'Acciones': num_acciones_actuales, 'Precio': precio_actual, 'Moneda': moneda,
                        'Valor de Mercado (€)': valor_mercado_eur,
                        'Yield (%)': round(yield_calculado * 100, 2), 
                        'Payout (%)': round(payout_calculado * 100, 2),
                        'PER': per_ratio 
                    })

            # --- LÓGICA DE DIVIDENDOS: SOLO HISTORIAL (FECHAS DE PAGO) ---
            dividendos_hist = empresa.dividends
            if not dividendos_hist.empty:
                for fecha_pago, dividendo_cantidad in dividendos_hist.items():
                    fecha_pago_naive = pd.to_datetime(fecha_pago).tz_localize(None)
                    if fecha_pago_naive.year < 2024: continue # O el año que quieras empezar a ver
                    
                    # Calcular acciones justo ANTES de esta fecha de pago
                    # (Técnicamente, para cobrar, hay que tenerlas antes de la ex-div date,
                    # pero usamos la fecha de pago como referencia para el cálculo de acciones)
                    trans_antes_del_pago = ticker_trans[ticker_trans['Fecha'] < fecha_pago_naive] 
                    if trans_antes_del_pago.empty: continue 
                    
                    compras = trans_antes_del_pago[trans_antes_del_pago['Tipo'] == 'Compra']['Acciones'].sum()
                    ventas = trans_antes_del_pago[trans_antes_del_pago['Tipo'] == 'Venta']['Acciones'].sum()
                    num_acciones_en_fecha = compras - ventas
                    
                    if num_acciones_en_fecha > 0:
                        importe_total_eur = round((num_acciones_en_fecha * dividendo_cantidad) * tasa_cambio, 2)
                        lista_dividendos.append({
                            'Ticker': ticker, 'Nombre': nombre_empresa, 'Sector': sector,
                            'Fecha Pago': fecha_pago_naive.date(), # <-- COLUMNA RENOMBRADA
                            'Acciones': num_acciones_en_fecha, 'Moneda': moneda,
                            'Div./Acción': dividendo_cantidad, 'Tasa de Cambio': tasa_cambio,
                            'Total Dividendo (€)': importe_total_eur
                        })
        except Exception as e:
            st.error(f"Error procesando {ticker}: {e}", icon="⚠️")
        
        progress_bar.progress((i + 1) / total_tickers, text=f"Buscando: {ticker}")
    
    progress_bar.empty() 

    if not lista_cartera_actual: df_cartera = pd.DataFrame()
    else:
        df_cartera = pd.DataFrame(lista_cartera_actual)
        df_cartera = df_cartera.sort_values(by='Valor de Mercado (€)', ascending=False).reset_index(drop=True)

    if not lista_dividendos: df_dividendos = pd.DataFrame()
    else:
        df_dividendos = pd.DataFrame(lista_dividendos)
        df_dividendos = df_dividendos.drop_duplicates(subset=['Ticker', 'Fecha Pago'], keep='last') # <-- Usa Fecha Pago
        df_dividendos['Fecha Pago'] = pd.to_datetime(df_dividendos['Fecha Pago']) # <-- Usa Fecha Pago
        df_dividendos = df_dividendos.sort_values(by='Fecha Pago').reset_index(drop=True) # <-- Usa Fecha Pago
        
    return df_cartera, df_dividendos

# --- 4. CONSTRUCCIÓN DE LA INTERFAZ (UI) ---

st.title("💰 Mi Dashboard de Dividendos")

if df_transacciones.empty:
    st.warning("No se ha cargado el archivo 'transacciones.csv' o está vacío.")
    st.stop()

tasas = get_exchange_rates()
df_cartera, df_dividendos = load_data(df_transacciones, tasas)
today = pd.to_datetime(datetime.now().date()) 

# --- SECCIÓN RESUMEN DE CARTERA ACTUAL ---
st.header("Resumen de Cartera Actual")
if df_cartera.empty:
    st.info("No se ha podido generar el resumen de cartera.")
else:
    total_valor_cartera = df_cartera['Valor de Mercado (€)'].sum()
    st.metric(label="Valor Total de Cartera (a día de hoy)", value=f"{total_valor_cartera:,.2f} €")
    
    st.dataframe(df_cartera.style.format({
        'Acciones': '{:g}',
        'Precio': '{:,.2f}', 
        'Valor de Mercado (€)': '{:,.2f} €',
        'Yield (%)': '{:,.2f}%', 
        'Payout (%)': '{:,.2f}%',
        'PER': '{:,.2f}' 
    }))

st.divider() 

# --- SECCIÓN HISTORIAL DE DIVIDENDOS ---
st.header("Historial y Previsión de Dividendos")
if df_dividendos.empty:
    st.warning("No se encontraron datos de dividendos para las transacciones.")
else:
    st.sidebar.header("Filtros de Dividendos")
    
    meses_espanol = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
    
    ano_actual = datetime.now().year
    anos_en_datos = sorted(df_dividendos['Fecha Pago'].dt.year.unique()) # <-- Usa Fecha Pago
    anos_futuros_extra = list(range(ano_actual, ano_actual + 6)) 
    anos_disponibles = sorted(list(set(anos_en_datos + anos_futuros_extra)))
    
    try: 
        default_index_year = anos_disponibles.index(ano_actual)
    except ValueError: 
        default_index_year = 0 
    
    ano_a_filtrar = st.sidebar.selectbox("Elige un Año:", options=anos_disponibles, index=default_index_year)
    mes_nombre = st.sidebar.selectbox("Elige un Mes:", options=meses_espanol, index=datetime.now().month - 1 )
    mes_a_filtrar = meses_espanol.index(mes_nombre) + 1 
    
    st.sidebar.divider()
    modo_resumen = st.sidebar.radio("Vista del Resumen Anual:",
        (f"Año {ano_a_filtrar} Completo", f"Año {ano_a_filtrar} hasta Hoy (YTD)", f"Resto del Año {ano_a_filtrar} (Próximos)"))
    
    st.subheader(f"Dividendos para {mes_nombre} de {ano_a_filtrar}")

    filtro_ano = df_dividendos['Fecha Pago'].dt.year == ano_a_filtrar # <-- Usa Fecha Pago
    filtro_mes = df_dividendos['Fecha Pago'].dt.month == mes_a_filtrar # <-- Usa Fecha Pago
    df_filtrado_fecha = df_dividendos[filtro_ano & filtro_mes].copy()

    if df_filtrado_fecha.empty: st.info(f"No se encontraron dividendos para {mes_nombre} de {ano_a_filtrar}.")
    else:
        total_mes = df_filtrado_fecha['Total Dividendo (€)'].sum()
        st.metric(label="Total Ingresos del Mes", value=f"{total_mes:,.2f} €")
        st.dataframe(df_filtrado_fecha.style.format({
            'Fecha Pago': '{:%d-%m-%Y}', # <-- Columna renombrada
            'Acciones': '{:g}', 'Total Dividendo (€)': '{:,.2f} €',
            'Div./Acción': '{:,.4f}', 'Tasa de Cambio': '{:,.4f}'}))

    st.divider() 
    st.subheader(f"Resumen de Dividendos para {ano_a_filtrar}")
    
    df_ano = df_dividendos[df_dividendos['Fecha Pago'].dt.year == ano_a_filtrar].copy() # <-- Usa Fecha Pago

    if modo_resumen == f"Año {ano_a_filtrar} hasta Hoy (YTD)":
        df_resumen = df_ano[df_ano['Fecha Pago'] <= today].copy() # <-- Usa Fecha Pago
        titulo_resumen = f"Pagos desde 01-01-{ano_a_filtrar} hasta {today.strftime('%d-%m-%Y')}"
    elif modo_resumen == f"Resto del Año {ano_a_filtrar} (Próximos)":
        df_resumen = df_ano[df_ano['Fecha Pago'] >= today].copy() # <-- Usa Fecha Pago
        titulo_resumen = f"Pagos desde {today.strftime('%d-%m-%Y')} hasta 31-12-{ano_a_filtrar}"
    else: # "Año Completo"
        df_resumen = df_ano.copy()
        titulo_resumen = f"Pagos de todo el año {ano_a_filtrar}"

    
    if df_resumen.empty:
        st.write(titulo_resumen)
        st.info(f"No se encontraron datos para la vista '{modo_resumen}'.")
    else:
        st.write("#### Desglose de Ingresos por Sector")
        df_sector_totals = df_resumen.groupby('Sector')['Total Dividendo (€)'].sum().reset_index()
        df_sector_totals = df_sector_totals[df_sector_totals['Total Dividendo (€)'] > 0]
        
        if not df_sector_totals.empty:
            fig_sector = px.pie(df_sector_totals, names='Sector', values='Total Dividendo (€)', 
                                title=f'Ingresos por Sector ({modo_resumen})', hole=0.3) 
            st.plotly_chart(fig_sector, use_container_width=True)
        else: st.info("No hay datos de sector para mostrar en el gráfico.")
        
        st.divider() 
        st.write(f"#### {titulo_resumen}")
        
        total_general = df_resumen['Total Dividendo (€)'].sum()
        st.metric(label="Total de la Vista Seleccionada", value=f"{total_general:,.2f} €")
        
        st.dataframe(df_resumen.style.format({
            'Fecha Pago': '{:%d-%m-%Y}', # <-- Columna renombrada
            'Acciones': '{:g}', 'Total Dividendo (€)': '{:,.2f} €',
            'Div./Acción': '{:,.4f}', 'Tasa de Cambio': '{:,.4f}'}))
