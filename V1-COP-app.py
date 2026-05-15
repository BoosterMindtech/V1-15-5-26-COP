import streamlit as st
import math
import plotly.graph_objects as go
import pandas as pd
import requests
import json
from datetime import datetime, timedelta

try:
    from CoolProp.CoolProp import PropsSI
    COOLPROP_OK = True
except ImportError:
    COOLPROP_OK = False

st.set_page_config(page_title="HVAC Predictive Diagnostics", page_icon="🔬", layout="wide")

st.markdown("""
<style>
footer{visibility:hidden;} .stDeployButton{display:none;}
.diag-ok   {background:#e8f5e9;border-left:5px solid #00c853;padding:10px 14px;border-radius:6px;margin:4px 0;}
.diag-warn {background:#fff8e1;border-left:5px solid #f59e0b;padding:10px 14px;border-radius:6px;margin:4px 0;}
.diag-bad  {background:#fdecea;border-left:5px solid #e53e3e;padding:10px 14px;border-radius:6px;margin:4px 0;}
.kpi-box   {background:#f0f4fa;border:1px solid #d1d9e6;border-radius:10px;padding:12px;text-align:center;}
.kpi-val   {font-size:1.9rem;font-weight:800;color:#0077cc;}
.kpi-lbl   {font-size:0.8rem;color:#6b7280;}
</style>
""", unsafe_allow_html=True)

# ── Tablas propiedades aproximadas ────────────────────────────────────────
REF_TABLES = {
    "R134a": {"h_liq": lambda T: 200+1.40*T, "h_vap": lambda T: 392+0.45*T, "cp_v":0.92,"cp_l":1.46},
    "R410A": {"h_liq": lambda T: 200+1.55*T, "h_vap": lambda T: 420+0.50*T, "cp_v":1.05,"cp_l":1.55},
    "R32":   {"h_liq": lambda T: 200+1.45*T, "h_vap": lambda T: 500+0.55*T, "cp_v":1.10,"cp_l":1.50},
    "R407C": {"h_liq": lambda T: 200+1.42*T, "h_vap": lambda T: 410+0.48*T, "cp_v":0.98,"cp_l":1.48},
    "R22":   {"h_liq": lambda T: 200+1.20*T, "h_vap": lambda T: 400+0.46*T, "cp_v":0.85,"cp_l":1.26},
    "R290":  {"h_liq": lambda T: 200+2.30*T, "h_vap": lambda T: 530+0.50*T, "cp_v":1.68,"cp_l":2.30},
}
T_SAT_APPROX = {
    "R134a": lambda p: -42.8+27.5*math.log(max(p,0.01)),
    "R410A": lambda p: -55.0+24.0*math.log(max(p,0.01)),
    "R32":   lambda p: -52.0+25.0*math.log(max(p,0.01)),
    "R407C": lambda p: -50.0+26.0*math.log(max(p,0.01)),
    "R22":   lambda p: -45.0+27.0*math.log(max(p,0.01)),
    "R290":  lambda p: -45.0+26.0*math.log(max(p,0.01)),
}

def get_enthalpies(ref, p1, T1, p2, T2, p3, T3, eta_is):
    tab = REF_TABLES.get(ref, REF_TABLES["R134a"])
    T_sat = T_SAT_APPROX.get(ref, T_SAT_APPROX["R134a"])
    if COOLPROP_OK:
        try:
            rname = "Propane" if ref=="R290" else ref
            h1  = PropsSI("H","P",p1*1e5,"T",T1+273.15,rname)/1000
            h2r = PropsSI("H","P",p2*1e5,"T",T2+273.15,rname)/1000
            h3  = PropsSI("H","P",p3*1e5,"T",T3+273.15,rname)/1000
            s1  = PropsSI("S","P",p1*1e5,"T",T1+273.15,rname)/1000
            h2s = PropsSI("H","P",p2*1e5,"S",s1*1000,rname)/1000
            T_evap_sat = PropsSI("T","P",p1*1e5,"Q",1,rname)-273.15
            T_cond_sat = PropsSI("T","P",p3*1e5,"Q",0,rname)-273.15
            return h1,h2r,h3,h2s,T_evap_sat,T_cond_sat,"CoolProp"
        except: pass
    T_evap_sat = T_sat(p1)
    T_cond_sat = T_sat(p3)
    h1  = tab["h_vap"](T_evap_sat) + tab["cp_v"]*max(T1-T_evap_sat,0)
    h3  = tab["h_liq"](T_cond_sat) - tab["cp_l"]*max(T_cond_sat-T3,0)
    dh_is = (h1-tab["h_liq"](T_evap_sat))*0.35*(p2/p1-1)
    h2s = h1+dh_is
    h2r = h1+dh_is/eta_is
    return h1,h2r,h3,h2s,T_evap_sat,T_cond_sat,"Tablas aprox."

# ── Motor de diagnóstico ciclo refrigerante ───────────────────────────────
def diagnostico_ciclo(T_evap_sat, T_cond_sat, T1, T2, T3, p1, p2,
                       h1, h2r, h3, h2s, eta_is, COP_R, COP_Carnot):
    diags = []
    SH = T1 - T_evap_sat
    SC = T_cond_sat - T3
    PR = p2 / p1
    eta_rel = COP_R / COP_Carnot * 100 if COP_Carnot > 0 else 0

    if eta_rel >= 55:
        diags.append(("ok","✅ COP global CORRECTO",f"η = {eta_rel:.1f}% del Carnot.","COP Global"))
    elif eta_rel >= 35:
        diags.append(("warn","⚠️ COP REDUCIDO",f"η = {eta_rel:.1f}%. Revisar componentes.","COP Global"))
    else:
        diags.append(("bad","❌ COP MUY BAJO",f"η = {eta_rel:.1f}%. Intervención necesaria.","COP Global"))

    if 4 <= SH <= 10:
        diags.append(("ok",f"✅ Sobrecalentamiento NORMAL: {SH:.1f}°C",
            "Válvula de expansión correctamente ajustada. Rango óptimo 4–10°C.","Válvula / Evaporador"))
    elif SH > 10:
        sev = "warn" if SH<=20 else "bad"
        icon = "⚠️" if SH<=20 else "❌"
        diags.append((sev,f"{icon} Sobrecalentamiento ALTO: {SH:.1f}°C",
            "Posibles causas: válvula de expansión cerrada en exceso, carga de refrigerante baja, "
            "filtro deshidratador obstruido, o evaporador incrustado (fouling interno).","Válvula / Evaporador"))
    else:
        diags.append(("bad",f"❌ Sobrecalentamiento BAJO: {SH:.1f}°C",
            "Riesgo de retorno de líquido al compresor. Válvula abierta en exceso o exceso de refrigerante.",
            "Válvula / Compresor"))

    if 3 <= SC <= 8:
        diags.append(("ok",f"✅ Subenfriamiento NORMAL: {SC:.1f}°C",
            "Condensador y carga de refrigerante correctos. Rango óptimo 3–8°C.","Condensador"))
    elif SC < 3:
        sev = "warn" if SC >= 0 else "bad"
        diags.append((sev,f"⚠️ Subenfriamiento BAJO: {SC:.1f}°C",
            "Posibles causas: carga de refrigerante insuficiente (fuga), condensador con fouling, "
            "o temperatura del agua/aire de condensación demasiado alta.","Condensador / Refrigerante"))
    else:
        diags.append(("warn",f"⚠️ Subenfriamiento ALTO: {SC:.1f}°C",
            "Posible exceso de carga de refrigerante.","Condensador"))

    if eta_is >= 0.70:
        diags.append(("ok",f"✅ Compresor EFICIENTE: η_is = {eta_is*100:.0f}%",
            "Compresor en buen estado mecánico.","Compresor"))
    elif eta_is >= 0.55:
        diags.append(("warn",f"⚠️ Compresor DEGRADADO: η_is = {eta_is*100:.0f}%",
            "Posible desgaste de válvulas internas, anillos o pérdida de hermeticidad. "
            "Revisar amperajes y ratio de compresión.","Compresor"))
    else:
        diags.append(("bad",f"❌ Compresor EN MAL ESTADO: η_is = {eta_is*100:.0f}%",
            "Probable avería interna: válvulas rotas, pistones desgastados, aceite contaminado. "
            "Intervención inmediata recomendada.","Compresor"))

    if 2.5 <= PR <= 5.0:
        diags.append(("ok",f"✅ Relación de compresión NORMAL: PR = {PR:.2f}",
            "Rango típico para chillers y bombas de calor: 2.5–5.0.","Ciclo"))
    elif PR > 5.0:
        sev = "warn" if PR<=7 else "bad"
        icon = "⚠️" if PR<=7 else "❌"
        diags.append((sev,f"{icon} Relación de compresión ALTA: PR = {PR:.2f}",
            "ΔT entre evaporación y condensación excesivo. Causas: condensador sucio/bloqueado, "
            "temperatura agua de torre alta, o setpoints mal ajustados. El compresor trabaja de más → COP cae.",
            "Condensador / Setpoints"))
    else:
        diags.append(("warn",f"⚠️ Relación de compresión BAJA: PR = {PR:.2f}",
            "Posible exceso de refrigerante o carga muy parcial.","Ciclo"))

    if 60 <= T2 <= 100:
        diags.append(("ok",f"✅ Temperatura descarga NORMAL: T₂ = {T2:.1f}°C",
            "Dentro del rango habitual para compresores (60–100°C).","Compresor"))
    elif T2 > 100:
        diags.append(("bad",f"❌ Temperatura descarga MUY ALTA: T₂ = {T2:.1f}°C",
            "Causas: falta de refrigerante, relación de compresión muy alta, condensador bloqueado "
            "o aceite contaminado. Puede dañar el compresor.","Compresor / Condensador"))
    else:
        diags.append(("warn",f"⚠️ Temperatura descarga BAJA: T₂ = {T2:.1f}°C",
            "Puede indicar retorno de líquido al compresor o carga muy parcial.","Compresor"))

    return diags, SH, SC, PR, eta_rel

# ── Motor de diagnóstico Método 1 ─────────────────────────────────────────
def diagnostico_agua(Q_frio, Q_calor, W_in, T_L, T_H, COP_R, COP_HP, COP_CR, COP_CHP):
    diags = []
    eta_R  = COP_R / COP_CR * 100 if COP_CR > 0 else 0
    eta_HP = COP_HP / COP_CHP * 100 if COP_CHP > 0 else 0
    bal_err = abs((Q_calor - Q_frio) - W_in) / W_in * 100 if W_in > 0 else 0
    DT = T_H - T_L

    if eta_R >= 55:
        diags.append(("ok","✅ COP chiller CORRECTO",f"COP={COP_R:.2f}, η={eta_R:.1f}% del ideal.","Global"))
    elif eta_R >= 35:
        diags.append(("warn","⚠️ COP chiller REDUCIDO",f"COP={COP_R:.2f}, η={eta_R:.1f}%. Revisar mantenimiento.","Global"))
    else:
        diags.append(("bad","❌ COP chiller MUY BAJO",f"COP={COP_R:.2f}, η={eta_R:.1f}%. Intervención necesaria.","Global"))

    if bal_err < 10:
        diags.append(("ok","✅ Balance energético CORRECTO",f"Error={bal_err:.1f}%. Sensores consistentes.","Medición"))
    elif bal_err < 20:
        diags.append(("warn","⚠️ Balance con DESVÍO",f"Error={bal_err:.1f}%. Revisar caudalímetros/sondas.","Medición"))
    else:
        diags.append(("bad","❌ Balance INCORRECTO",f"Error={bal_err:.1f}%. Posible fallo de sensor o fuga.","Medición"))

    if DT < 8:
        diags.append(("ok",f"✅ ΔT condensación–evaporación OK: {DT:.1f}°C","Condición de trabajo favorable.","Ciclo"))
    elif DT < 20:
        diags.append(("warn",f"⚠️ ΔT ELEVADO: {DT:.1f}°C",
            "Aumento de ΔT reduce el COP. Revisar setpoints o limpieza de intercambiadores.","Intercambiadores"))
    else:
        diags.append(("bad",f"❌ ΔT MUY ALTO: {DT:.1f}°C",
            "COP cae drásticamente. Muy probable fouling en condensador/evaporador o agua de torre caliente.",
            "Condensador / Evaporador"))
    return diags, eta_R, eta_HP, bal_err

# ── Módulo ThingsBoard API ────────────────────────────────────────────────
def tb_get_token(host, username, password):
    """Obtiene JWT token de ThingsBoard."""
    url = f"{host}/api/auth/login"
    r = requests.post(url, json={"username": username, "password": password}, timeout=10)
    r.raise_for_status()
    return r.json()["token"]

def tb_get_telemetry(host, token, device_id, keys, start_ts, end_ts, limit=1000):
    """Lee telemetría histórica de un dispositivo ThingsBoard."""
    headers = {"X-Authorization": f"Bearer {token}"}
    keys_str = ",".join(keys)
    url = (f"{host}/api/plugins/telemetry/DEVICE/{device_id}/values/timeseries"
           f"?keys={keys_str}&startTs={start_ts}&endTs={end_ts}&limit={limit}&orderBy=ASC")
    r = requests.get(url, headers=headers, timeout=15)
    r.raise_for_status()
    return r.json()

def tb_get_latest(host, token, device_id, keys):
    """Lee último valor de cada clave."""
    headers = {"X-Authorization": f"Bearer {token}"}
    keys_str = ",".join(keys)
    url = f"{host}/api/plugins/telemetry/DEVICE/{device_id}/values/timeseries?keys={keys_str}"
    r = requests.get(url, headers=headers, timeout=10)
    r.raise_for_status()
    return {k: float(v[0]["value"]) for k, v in r.json().items() if v}

def parse_tb_history(raw, keys):
    """Convierte respuesta de ThingsBoard en DataFrame."""
    dfs = []
    for key in keys:
        if key in raw and raw[key]:
            df_k = pd.DataFrame(raw[key])
            df_k["ts"] = pd.to_datetime(df_k["ts"], unit="ms")
            df_k["value"] = df_k["value"].astype(float)
            df_k = df_k.rename(columns={"value": key}).set_index("ts")
            dfs.append(df_k[[key]])
    if dfs:
        return pd.concat(dfs, axis=1).sort_index()
    return pd.DataFrame()

# ── UI principal ──────────────────────────────────────────────────────────
st.markdown("## 🔬 HVAC Predictive Diagnostics")
st.markdown("Sistema de diagnóstico predictivo para **bombas de calor y enfriadoras** en edificios.")
if not COOLPROP_OK:
    st.info("💡 CoolProp no instalado – se usan tablas internas. Instala `CoolProp` para mayor precisión.")

# ── Sidebar configuración fuente de datos ─────────────────────────────────
with st.sidebar:
    st.markdown("## ⚙️ Fuente de datos")
    fuente = st.radio("Modo de entrada", ["✍️ Manual", "🌐 ThingsBoard API"], key="fuente")

    if "API" in fuente:
        st.markdown("### Conexión ThingsBoard")
        tb_host = st.text_input("Host (ej: https://thingsboard.cloud)", value="https://thingsboard.cloud", key="tb_host")
        tb_user = st.text_input("Usuario (email)", key="tb_user")
        tb_pass = st.text_input("Contraseña", type="password", key="tb_pass")
        tb_dev  = st.text_input("Device ID (UUID)", key="tb_dev")

        st.markdown("### Mapeo de claves de telemetría")
        st.markdown("*Escribe el nombre exacto de la clave en ThingsBoard*")

        metodo_api = st.radio("Método de cálculo API", ["Método 1 (agua/aire)", "Método 2 (refrigerante)"], key="metodo_api")

        if "1" in metodo_api:
            k_tie = st.text_input("T entrada evap (°C)",  value="T_in_evap",  key="k_tie")
            k_toe = st.text_input("T salida evap (°C)",   value="T_out_evap", key="k_toe")
            k_tic = st.text_input("T entrada cond (°C)",  value="T_in_cond",  key="k_tic")
            k_toc = st.text_input("T salida cond (°C)",   value="T_out_cond", key="k_toc")
            k_qe  = st.text_input("Caudal evap (m³/h)",   value="flow_evap",  key="k_qe")
            k_qc  = st.text_input("Caudal cond (m³/h)",   value="flow_cond",  key="k_qc")
            k_w   = st.text_input("Potencia eléctrica (kW)", value="power_kw", key="k_w")
            API_KEYS_M1 = [k_tie, k_toe, k_tic, k_toc, k_qe, k_qc, k_w]
        else:
            k_p1  = st.text_input("Presión succión p₁ (bar)", value="pressure_low",  key="k_p1")
            k_T1  = st.text_input("T succión T₁ (°C)",        value="temp_suction",  key="k_T1")
            k_p2  = st.text_input("Presión descarga p₂ (bar)", value="pressure_high", key="k_p2")
            k_T2  = st.text_input("T descarga T₂ (°C)",        value="temp_discharge",key="k_T2")
            k_p3  = st.text_input("Presión condensación p₃ (bar)", value="pressure_cond", key="k_p3")
            k_T3  = st.text_input("T salida condensador T₃ (°C)", value="temp_cond_out", key="k_T3")
            API_KEYS_M2 = [k_p1, k_T1, k_p2, k_T2, k_p3, k_T3]

        dias_hist = st.slider("Días de histórico a cargar", 1, 90, 7, key="dias_hist")

        if st.button("🔌 Conectar y cargar datos", key="btn_connect"):
            try:
                with st.spinner("Conectando a ThingsBoard..."):
                    token = tb_get_token(tb_host, tb_user, tb_pass)
                    end_ts   = int(datetime.now().timestamp() * 1000)
                    start_ts = int((datetime.now() - timedelta(days=dias_hist)).timestamp() * 1000)
                    keys_to_read = API_KEYS_M1 if "1" in metodo_api else API_KEYS_M2
                    latest = tb_get_latest(tb_host, token, tb_dev, keys_to_read)
                    raw_hist = tb_get_telemetry(tb_host, token, tb_dev, keys_to_read, start_ts, end_ts)
                    df_hist  = parse_tb_history(raw_hist, keys_to_read)
                    st.session_state["tb_latest"]    = latest
                    st.session_state["tb_hist"]      = df_hist
                    st.session_state["tb_connected"] = True
                    st.session_state["tb_metodo"]    = metodo_api
                    st.session_state["tb_keys"]      = {
                        "tie":k_tie,"toe":k_toe,"tic":k_tic,"toc":k_toc,
                        "qe":k_qe,"qc":k_qc,"w":k_w
                    } if "1" in metodo_api else {
                        "p1":k_p1,"T1":k_T1,"p2":k_p2,"T2":k_T2,"p3":k_p3,"T3":k_T3
                    }
                st.success(f"✅ Conectado. {len(df_hist)} registros cargados.")
            except Exception as e:
                st.error(f"❌ Error conexión: {e}")
                st.session_state["tb_connected"] = False

    st.markdown("---")
    st.markdown("### Método de análisis")
    if "API" in fuente and st.session_state.get("tb_connected"):
        metodo = "🌐 Desde ThingsBoard"
        st.info(f"Datos cargados desde API")
    else:
        metodo = st.radio("Selecciona método",
            ["🌡️ Método 1 – Agua/Aire","🔬 Método 2 – Ciclo refrigerante"],
            key="metodo_sel")

# ── ÁREA PRINCIPAL ────────────────────────────────────────────────────────

# ─── SI VIENE DE THINGSBOARD ─────────────────────────────────────────────
if "API" in fuente and st.session_state.get("tb_connected"):
    latest = st.session_state["tb_latest"]
    df_hist = st.session_state["tb_hist"]
    keys    = st.session_state["tb_keys"]
    met_api = st.session_state["tb_metodo"]

    st.markdown("### 🌐 Datos en tiempo real – ThingsBoard")
    # Mostrar últimos valores
    cols_raw = st.columns(len(latest))
    for i,(k,v) in enumerate(latest.items()):
        cols_raw[i].metric(k, f"{v:.2f}")

    # Histórico
    if not df_hist.empty:
        st.markdown("#### 📈 Evolución histórica de variables")
        fig_hist = go.Figure()
        for col in df_hist.columns:
            fig_hist.add_trace(go.Scatter(x=df_hist.index, y=df_hist[col],
                name=col, mode="lines", line=dict(width=1.5)))
        fig_hist.update_layout(title="Histórico de sensores",
            height=320, paper_bgcolor="white", plot_bgcolor="#f8fafc",
            legend=dict(orientation="h", yanchor="bottom", y=1.05, xanchor="center", x=0.5),
            margin=dict(l=40,r=20,t=60,b=40))
        st.plotly_chart(fig_hist, use_container_width=True)

    # Calcular y diagnosticar con últimos valores
    st.markdown("#### 🔍 Diagnóstico del último instante")
    if "1" in met_api:
        try:
            cp=4.186; rho=1000
            T_ie = latest[keys["tie"]]; T_oe = latest[keys["toe"]]
            T_ic = latest[keys["tic"]]; T_oc = latest[keys["toc"]]
            Qe   = latest[keys["qe"]];  Qc   = latest[keys["qc"]]
            W    = latest[keys["w"]]
            m_e = Qe*rho/3600; m_c = Qc*rho/3600
            Q_frio  = m_e*cp*abs(T_ie-T_oe)
            Q_calor = m_c*cp*abs(T_oc-T_ic)
            COP_R  = Q_frio/W if W>0 else 0
            COP_HP = Q_calor/W if W>0 else 0
            T_L_K = (T_ie+T_oe)/2+273.15; T_H_K = (T_ic+T_oc)/2+273.15
            COP_CR = T_L_K/(T_H_K-T_L_K) if T_H_K>T_L_K else 999
            COP_CHP= T_H_K/(T_H_K-T_L_K) if T_H_K>T_L_K else 999
            diags,eta_R,eta_HP,b_err = diagnostico_agua(
                Q_frio,Q_calor,W,(T_ie+T_oe)/2,(T_ic+T_oc)/2,COP_R,COP_HP,COP_CR,COP_CHP)
            k1,k2,k3,k4 = st.columns(4)
            k1.metric("COP Chiller",f"{COP_R:.2f}"); k2.metric("COP BC",f"{COP_HP:.2f}")
            k3.metric("η/Carnot",f"{eta_R:.1f}%"); k4.metric("Q frío",f"{Q_frio:.1f} kW")
            for nivel,titulo,detalle,comp in diags:
                st.markdown(f'''<div class="diag-{nivel}"><b>[{comp}] {titulo}</b><br><small>{detalle}</small></div>''',
                    unsafe_allow_html=True)
        except Exception as e:
            st.error(f"Error cálculo API M1: {e}")

# ─── MÉTODO 1 MANUAL ─────────────────────────────────────────────────────
elif "1" in metodo:
    st.subheader("🌡️ Método 1 – Medidas de agua / aire")
    c1,c2,c3 = st.columns(3)
    with c1:
        st.markdown("**Evaporador**")
        T_in_evap  = st.number_input("T entrada agua evap (°C)", value=12.0,step=0.1,key="m1_tie")
        T_out_evap = st.number_input("T salida agua evap (°C)",  value=7.0, step=0.1,key="m1_toe")
        Q_evap_m3h = st.number_input("Caudal agua evap (m³/h)", min_value=0.1,value=30.0,key="m1_qe")
    with c2:
        st.markdown("**Condensador**")
        T_in_cond  = st.number_input("T entrada agua cond (°C)", value=30.0,step=0.1,key="m1_tic")
        T_out_cond = st.number_input("T salida agua cond (°C)",  value=35.0,step=0.1,key="m1_toc")
        Q_cond_m3h = st.number_input("Caudal agua cond (m³/h)", min_value=0.1,value=36.0,key="m1_qc")
    with c3:
        st.markdown("**Eléctrico**")
        P_comp = st.number_input("Potencia compresor (kW)", min_value=0.1,value=100.0,key="m1_pc")
        P_aux  = st.number_input("Potencia auxiliares (kW)",min_value=0.0,value=5.0,  key="m1_pa")
        cop_cat= st.number_input("COP catálogo (opcional)",min_value=0.0,value=0.0,step=0.1,key="m1_cat")

    if st.button("⚡ Analizar", key="calc_m1"):
        cp=4.186; rho=1000
        W_in   = P_comp+P_aux
        m_e    = Q_evap_m3h*rho/3600
        m_c    = Q_cond_m3h*rho/3600
        Q_frio  = m_e*cp*abs(T_in_evap-T_out_evap)
        Q_calor = m_c*cp*abs(T_out_cond-T_in_cond)
        COP_R  = Q_frio/W_in  if W_in>0 else 0
        COP_HP = Q_calor/W_in if W_in>0 else 0
        T_L_K  = (T_in_evap+T_out_evap)/2+273.15
        T_H_K  = (T_in_cond+T_out_cond)/2+273.15
        COP_CR = T_L_K/(T_H_K-T_L_K) if T_H_K>T_L_K else 999
        COP_CHP= T_H_K/(T_H_K-T_L_K) if T_H_K>T_L_K else 999
        diags,eta_R,eta_HP,b_err = diagnostico_agua(
            Q_frio,Q_calor,W_in,(T_in_evap+T_out_evap)/2,(T_in_cond+T_out_cond)/2,
            COP_R,COP_HP,COP_CR,COP_CHP)

        st.markdown("### 📊 KPIs")
        k1,k2,k3,k4,k5 = st.columns(5)
        for col,val,lbl in [(k1,f"{COP_R:.2f}","COP Chiller"),(k2,f"{COP_HP:.2f}","COP Bomba Calor"),
            (k3,f"{COP_CR:.2f}","COP Carnot"),(k4,f"{eta_R:.1f}%","η / Carnot"),(k5,f"{Q_frio:.1f} kW","Q frío")]:
            col.markdown(f'''<div class="kpi-box"><div class="kpi-val">{val}</div><div class="kpi-lbl">{lbl}</div></div>''',unsafe_allow_html=True)

        if cop_cat>0:
            dev=(COP_R-cop_cat)/cop_cat*100
            c="ok" if abs(dev)<10 else ("warn" if abs(dev)<25 else "bad")
            st.markdown(f'''<div class="diag-{c}">📋 <b>Desviación vs catálogo:</b> COP real {COP_R:.2f} vs nominal {cop_cat:.2f} → {dev:+.1f}%</div>''',unsafe_allow_html=True)

        st.markdown("### 🔍 Diagnóstico")
        for nivel,titulo,detalle,comp in diags:
            st.markdown(f'''<div class="diag-{nivel}"><b>[{comp}] {titulo}</b><br><small>{detalle}</small></div>''',unsafe_allow_html=True)

        cats=["COP η%","Q_frío","Q_calor","Balance","ΔT trabajo"]
        DT=(T_in_cond+T_out_cond)/2-(T_in_evap+T_out_evap)/2
        vals=[min(eta_R,100),min(Q_frio/5,100),min(Q_calor/5,100),max(0,100-b_err*3),max(0,100-DT*5)]
        fig=go.Figure(go.Bar(x=cats,y=vals,
            marker_color=["#00c853" if v>=60 else "#f59e0b" if v>=35 else "#e53e3e" for v in vals],
            text=[f"{v:.0f}" for v in vals],textposition="outside"))
        fig.update_layout(title="Indicadores de rendimiento (100 = óptimo)",yaxis_range=[0,115],
            height=280,paper_bgcolor="white",plot_bgcolor="#f8fafc",
            margin=dict(l=40,r=20,t=50,b=40))
        st.plotly_chart(fig,use_container_width=True)

# ─── MÉTODO 2 MANUAL ─────────────────────────────────────────────────────
else:
    st.subheader("🔬 Método 2 – Ciclo termodinámico del refrigerante")
    c1,c2,c3 = st.columns(3)
    with c1:
        ref     = st.selectbox("Refrigerante", list(REF_TABLES.keys()), key="m2_ref")
        eta_is  = st.slider("η_is compresor (%)", 40, 100, 72, key="m2_eta") / 100
        cop_cat = st.number_input("COP catálogo (opcional)", min_value=0.0, value=0.0, step=0.1, key="m2_cat")
        P_elec  = st.number_input("Potencia eléctrica medida (kW)", min_value=0.0, value=0.0, step=0.5, key="m2_pe")
        m_ref   = st.number_input("Caudal másico ref. (kg/s)",      min_value=0.0, value=0.5, step=0.05, key="m2_mr")
    with c2:
        st.markdown("**Estado 1 – Succión** (entrada compresor)")
        p1 = st.number_input("p₁ presión succión (bar abs)", min_value=0.3, value=3.5,  step=0.1, key="m2_p1")
        T1 = st.number_input("T₁ temperatura succión (°C)",             value=5.0,  step=0.5, key="m2_T1")
        st.markdown("**Estado 2 – Descarga** (salida compresor)")
        p2 = st.number_input("p₂ presión descarga (bar abs)", min_value=1.0, value=10.0, step=0.1, key="m2_p2")
        T2 = st.number_input("T₂ temperatura descarga (°C)",             value=65.0, step=0.5, key="m2_T2")
    with c3:
        st.markdown("**Estado 3 – Salida condensador** (líquido subenfriado)")
        p3 = st.number_input("p₃ presión cond. (bar abs)", min_value=1.0, value=10.0, step=0.1, key="m2_p3")
        T3 = st.number_input("T₃ temperatura salida cond. (°C)",          value=38.0, step=0.5, key="m2_T3")
        st.markdown("**Estado 4 – Entrada evaporador**")
        st.info("h₄ = h₃ (expansión isoentálpica) → no necesita sonda en la válvula.")

    if st.button("⚡ Analizar ciclo", key="calc_m2"):
        try:
            h1,h2r,h3,h2s,T_evap_sat,T_cond_sat,method = get_enthalpies(ref,p1,T1,p2,T2,p3,T3,eta_is)
            h4 = h3
            q_evap = h1-h4; q_cond = h2r-h3; w_comp = h2r-h1
            eta_is_calc = (h2s-h1)/(h2r-h1) if (h2r-h1)>0 else eta_is

            if q_evap<=0 or w_comp<=0:
                st.error("❌ Datos inconsistentes. Verifica que p₂>p₁ y que T₁ > T_sat(p₁).")
            else:
                COP_R  = q_evap/w_comp
                COP_HP = q_cond/w_comp
                T_L_K  = T_evap_sat+273.15; T_H_K = T_cond_sat+273.15
                COP_CR = T_L_K/(T_H_K-T_L_K) if T_H_K>T_L_K else 999
                SH = T1-T_evap_sat; SC = T_cond_sat-T3

                diags,SH_d,SC_d,PR,eta_rel = diagnostico_ciclo(
                    T_evap_sat,T_cond_sat,T1,T2,T3,p1,p2,h1,h2r,h3,h2s,eta_is_calc,COP_R,COP_CR)

                st.caption(f"Motor: {method}")
                st.markdown("### 📊 KPIs del ciclo")
                k1,k2,k3,k4,k5,k6 = st.columns(6)
                for col,val,lbl in [
                    (k1,f"{COP_R:.2f}","COP Chiller"),(k2,f"{COP_HP:.2f}","COP Bomba Calor"),
                    (k3,f"{COP_CR:.2f}","COP Carnot"),(k4,f"{eta_rel:.1f}%","η / Carnot"),
                    (k5,f"{SH:.1f}°C","Sobrecalentamiento"),(k6,f"{SC:.1f}°C","Subenfriamiento")]:
                    col.markdown(f'''<div class="kpi-box"><div class="kpi-val">{val}</div><div class="kpi-lbl">{lbl}</div></div>''',unsafe_allow_html=True)

                if cop_cat>0:
                    dev=(COP_R-cop_cat)/cop_cat*100
                    c="ok" if abs(dev)<10 else ("warn" if abs(dev)<25 else "bad")
                    st.markdown(f'''<div class="diag-{c}">📋 <b>Desviación vs catálogo:</b> {COP_R:.2f} vs {cop_cat:.2f} → {dev:+.1f}%</div>''',unsafe_allow_html=True)

                if P_elec>0 and m_ref>0:
                    W_calc = m_ref*w_comp
                    dev_e = abs(W_calc-P_elec)/P_elec*100
                    c="ok" if dev_e<15 else ("warn" if dev_e<30 else "bad")
                    st.markdown(f'''<div class="diag-{c}">⚡ <b>Validación eléctrica:</b> W_calc={W_calc:.1f} kW vs medido={P_elec:.1f} kW (desv. {dev_e:.1f}%)</div>''',unsafe_allow_html=True)

                st.markdown("### 🔍 Diagnóstico por componente")
                comp_dict = {}
                for nivel,titulo,detalle,comp in diags:
                    comp_dict.setdefault(comp,[]).append((nivel,titulo,detalle))
                for comp,items in comp_dict.items():
                    with st.expander(f"🔧 **{comp}**", expanded=True):
                        for nivel,titulo,detalle in items:
                            st.markdown(f'''<div class="diag-{nivel}"><b>{titulo}</b><br><small>{detalle}</small></div>''',unsafe_allow_html=True)

                # Tabla estados
                st.markdown("### 🗂️ Estados del ciclo")
                df_estados = pd.DataFrame({
                    "Estado":["1 – Succión","2 – Descarga","3 – Salida cond.","4 – Entrada evap."],
                    "Presión (bar)":[p1,p2,p3,p1],
                    "T medida (°C)":[T1,T2,T3,"—"],
                    "T saturación (°C)":[f"{T_evap_sat:.1f}","—",f"{T_cond_sat:.1f}",f"{T_evap_sat:.1f}"],
                    "Entalpía (kJ/kg)":[f"{h1:.2f}",f"{h2r:.2f}",f"{h3:.2f}",f"{h4:.2f}"],
                })
                st.dataframe(df_estados, use_container_width=True, hide_index=True)

                # Diagrama p-h
                st.markdown("### 📈 Diagrama p-h")
                h_pts=[h4,h1,h2r,h3,h4]; p_pts=[p1,p1,p2,p3,p1]
                lbls=["4 Expansión","1 Succión","2 Descarga","3 Cond.",""]
                fig2=go.Figure()
                fig2.add_trace(go.Scatter(x=h_pts,y=p_pts,mode="lines+markers+text",
                    line=dict(color="#0077cc",width=2.5),
                    marker=dict(size=10,color=["#6baed6","#0077cc","#e53e3e","#00c853","#6baed6"]),
                    text=lbls,textposition="top center"))
                fig2.add_annotation(x=(h1+h4)/2,y=p1*0.8,text=f"q_evap={q_evap:.1f} kJ/kg",showarrow=False,font=dict(color="#0077cc",size=11))
                fig2.add_annotation(x=(h2r+h3)/2,y=p2*1.1,text=f"q_cond={q_cond:.1f} kJ/kg",showarrow=False,font=dict(color="#e53e3e",size=11))
                fig2.update_yaxes(type="log",title_text="Presión (bar)")
                fig2.update_xaxes(title_text="Entalpía h (kJ/kg)")
                fig2.update_layout(
                    title=f"{ref} | SH={SH:.1f}°C | SC={SC:.1f}°C | PR={PR:.2f} | COP={COP_R:.2f}",
                    height=380,paper_bgcolor="white",plot_bgcolor="#f8fafc",
                    margin=dict(l=50,r=20,t=60,b=40))
                st.plotly_chart(fig2,use_container_width=True)

        except Exception as e:
            st.error(f"Error en el cálculo: {e}")

st.markdown("---")
st.markdown("<small>🔬 <b>HVAC Predictive Diagnostics v2</b> · Motor termodinámico (ciclo compresión vapor) · Booster MT</small>",unsafe_allow_html=True)
