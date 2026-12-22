# Combined 4 Index (Upstox) - Private dashboard

Sample mode (token vagar) + Live mode (Upstox API). Order nathi mukto, fakt vishleshan.

## Deploy (Render)
1. Aa folder GitHub par mukho.
2. Render -> Web Service -> aa repo.
   Build: `pip install -r requirements.txt`
   Start: `gunicorn app:app --workers 1 --threads 4 --timeout 60 --bind 0.0.0.0:$PORT`
   (workers=1 jaruri chhe, kemke token server memory ma rahe chhe.)
3. Environment variables:
   - `APP_PASSWORD` = tamaro password (JARURI. Vagar live mode band rahe chhe.)
   - `SECRET_KEY` = lambo random text
4. Free plan ma server sute chhe; market time ma kholi ne use karo.

## Use
1. Sample mode: login karo -> demo data thi chart, S/R, signals jovo.
2. Live mode: "Four Index Setup" ma darek index mate **Find** dabavi sacho instrument key chuno.
   BSE na SNSX60 / SS6535 na key na male to mane janavo.
3. Roj sawaare navo Upstox access token "Connect token" ma paste karo.
4. Reference close = je divase 25,000 gano te divasno close (default 18 Dec 2026).

## Logic
- 5 min OHLC -> darek index ni ref close thi bhago -> Base x (1/4) -> sarvalo -> combined 5 min
- 25 min candle (09:15 thi), 4 kalak candle (09:15-13:15, 13:15-15:30)
- S/R: 4h swing high/low ne cluster kari nazdik na 3 upar / 3 niche. Manual levels pan umeri shako.
- Signals (25 min close par): Breakout/Breakdown, Support bounce, Resistance rejection.
  Same level par 6 candle cooldown. Signals ordar nathi, backtest pan nathi.
- Token ane password browser storage ma save nathi thata.

## Maryada
- Upstox na live endpoints (v3 historical/intraday) meh Upstox sathe chalavi ne test nathi kari.
  Sample mode ane mock-live test pass thaya chhe. Live ma pehli vaar error aave to message mane moklo.
- Combined index par seedhu trading nathi thatu.
