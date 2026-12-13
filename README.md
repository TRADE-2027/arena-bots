# Arena de Bots

Experimento personal: bots de trading que compiten con **dinero simulado** sobre **precios reales**
(empresas y ETFs de EE.UU. vía Yahoo Finance; cripto vía Binance). No opera dinero real, no usa claves
y no se conecta a ninguna cuenta de inversión. Nada de esto es recomendación de inversión.

- `arena.py`: el motor (corre cada hora con GitHub Actions, `.github/workflows/arena.yml`).
- `examen.py`: examen de graduación contra 200 "monos" al azar.
- Páginas: `vida.html`, `tablero.html`, `examen.html`.
