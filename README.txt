GG Group — initial prototype
Windows PowerShell:
py -m pip install -r requirements.txt
$env:APP_PASSWORD='choose-a-strong-password'
py app.py
Open http://127.0.0.1:8000 ; username gg.
Optional environment variables WB_TOKEN_GURGEN and WB_TOKEN_NONA: set locally, never share in chat. Use least privilege.
For iPhone access deploy behind HTTPS with a production WSGI server, e.g. waitress-serve --listen=127.0.0.1:8000 app:app and an HTTPS reverse proxy. Do not expose HTTP Basic auth over plain HTTP.
This prototype parses article/barcode pairs and checks duplicates within input, not existing WB inventory. API ping is optional and unverified live. No competitor lookup, price calculation, image copying or card publication yet. Markup field is a placeholder. Barcode length check is not barcode authenticity validation.
