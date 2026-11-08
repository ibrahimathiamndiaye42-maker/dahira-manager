# À lancer depuis le dossier dahira-manager :  .\scripts\start-backend.ps1
Set-Location "$PSScriptRoot\..\backend"
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "Fichier .env créé : modifiez SECRET_KEY et JWT_SECRET_KEY." }
$env:FLASK_APP = "wsgi.py"
flask db upgrade
flask run --port 5000
