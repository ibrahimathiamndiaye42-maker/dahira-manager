# À lancer dans un SECOND terminal PowerShell :  .\scripts\start-frontend.ps1
Set-Location "$PSScriptRoot\..\frontend"
npm install
npm run dev
