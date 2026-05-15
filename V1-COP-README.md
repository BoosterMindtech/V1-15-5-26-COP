# HVAC Predictive Diagnostics v2

App Streamlit de diagnóstico predictivo para bombas de calor y enfriadoras HVAC.

## Funcionalidades

### Entrada de datos
- **Manual**: introduce los valores directamente en la app
- **ThingsBoard API**: conecta con tu servidor ThingsBoard, lee datos en tiempo real e histórico

### Métodos de análisis
- **Método 1** – Agua/aire: caudales + temperaturas agua + potencia eléctrica
- **Método 2** – Ciclo refrigerante: presiones y temperaturas en los 4 estados del ciclo

### Diagnóstico automático por componente
| Componente | Qué detecta |
|---|---|
| COP Global | Rendimiento vs Carnot, desviación vs catálogo |
| Válvula / Evaporador | Sobrecalentamiento alto/bajo |
| Condensador | Subenfriamiento bajo (fouling, falta gas), alto (exceso gas) |
| Compresor | η_is degradada, T descarga anormal, retorno de líquido |
| Ciclo | Relación de compresión alta (condensador sucio/bloqueado) |
| Medición | Balance energético incorrecto (fallo sensor) |

### Módulo ThingsBoard API
- Login con usuario/contraseña → JWT token automático
- Mapeo libre de claves de telemetría (configurable en sidebar)
- Carga de histórico configurable (1–90 días)
- Diagnóstico sobre el último valor recibido
- Gráfico de evolución histórica de todas las variables

## Instalación local

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Despliegue Streamlit Cloud

1. Sube los archivos a un repositorio GitHub
2. Conecta en https://share.streamlit.io
3. CoolProp se instala automáticamente

## Refrigerantes soportados
R134a, R410A, R32, R407C, R22, R290

## Conexión ThingsBoard
- Host: URL completa (ej: https://thingsboard.cloud)
- Device ID: UUID del dispositivo (visible en la URL del dispositivo)
- Claves: nombres exactos de las telemetrías configuradas en ThingsBoard
