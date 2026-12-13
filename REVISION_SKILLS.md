# Revisión de skills de trading (12-dic-2026)

Ninguna se instaló. Se descargaron a una carpeta temporal y se leyeron solo como referencia;
sus ideas se reescribieron dentro de `arena.py` (sin usar su código).

| Skill | Publica | Popularidad | Veredicto |
|---|---|---|---|
| `tradermonty/claude-trading-skills` | tradermonty (GitHub), licencia MIT | 10,768 estrellas · 4.1K instalaciones · actualizado 13-dic-2026 | **Útil como referencia.** 80 skills, casi todas para acciones de EE.UU. que piden clave de FMP/Finviz/Alpaca. Sin `curl \| bash`. Las de cripto (crypto-regime-analyzer) usan datos públicos sin clave. Trae tareas programadas de macOS (launchd) para su propio desarrollo: no aplican en Windows. |
| `jeremylongshore/.../backtesting-trading-strategies` | Jeremy Longshore / Intent Solutions, MIT | 2,991 estrellas · 4.9K instalaciones | **Bajo riesgo.** 14 archivos. Solo lee precios de Yahoo Finance / CoinGecko, sin claves; pide instalar pandas, yfinance. Estrategias clásicas (la mayoría ya estaban en la arena). |
| `hypier/tradingview-quantitative-skills` | hypier, sin licencia | 16 estrellas · 1.6K instalaciones | **Descartada.** Su propio archivo dice que está abandonada y pide instalar otro paquete (no se siguió esa instrucción). Depende de una API de terceros (tradingviewapi.com vía RapidAPI) con clave de pago; no es TradingView oficial. |

## Lo que se tomó para la arena
- **Cohete** ← "momentum" de backtesting-trading-strategies (adaptado a velas de 1h: +3% en 24h).
- **Régimen** ← crypto-regime-analyzer (versión simplificada: sin dominancia de BTC ni funding).
- **Equilibrista** ← volatility-target-sizer (volatilidad objetivo 50% anual, tope 25% por moneda).
- **Prudente** ← drawdown-circuit-breaker aplicado sobre las señales de Cruce.

## Idea pendiente que vale la pena
`backtesting-trading-strategies` trae **walk-forward** (probar en un periodo y validar en otro).
Antes de pasar cualquier bot a dinero real conviene correrlo así para no confundir suerte con habilidad.
