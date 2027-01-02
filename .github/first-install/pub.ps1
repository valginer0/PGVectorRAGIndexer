param($mode)
$py=(Get-Command python).Source; $app="$env:USERPROFILE\PGVectorRAGIndexer"
function Look($when){ "##### $when"; "version $(Get-Content $app\VERSION)"
  foreach($n in 1..40){ $h="$(curl.exe -s -m 5 http://localhost:8000/health)"; if($h -match '"status":"healthy"'){ "healthy after $($n*10)s"; break }; sleep 10 }
  [regex]::Match($h,'"total_chunks":\d+,"total_documents":\d+').Value
  (curl.exe -s http://localhost:8000/api/v1/documents | Out-String) -replace '(?s)^(.{500}).*','$1'
  @{query='demo queries of the corpus';top_k=2}|ConvertTo-Json -Compress | Set-Content q.json
  (curl.exe -s -m 120 -H 'Content-Type: application/json' -d '@q.json' http://localhost:8000/api/v1/search | Out-String) -replace '(?s)^(.{500}).*','$1'
  docker ps --format '{{.Image}} {{.Status}}'; docker volume ls
  Get-ItemProperty HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\* | ? DisplayName -match 'PGVector' | select DisplayName,DisplayVersion }
function Messy { foreach($f in 'typed_cover_scanned_contract.pdf','multi_sheet.xlsx','dark_screen.png','large_list.csv'){ (curl.exe -s -m 300 -F "file=@.github\first-install\$f" http://localhost:8000/api/v1/upload-and-index | Out-String) }
  foreach($q in 'Osterhaus cancellation penalty','00932 copper kettle','Marguerite Oldfield contact person','Zanderhoff ochre'){ @{query=$q;top_k=1}|ConvertTo-Json -Compress | Set-Content q.json
    "MESSY $q => " + (curl.exe -s -m 120 -H 'Content-Type: application/json' -d '@q.json' http://localhost:8000/api/v1/search | Out-String) } }
function FreshPath { $env:PATH=[Environment]::ExpandEnvironmentVariables([Environment]::GetEnvironmentVariable("Path","User")+";"+[Environment]::GetEnvironmentVariable("Path","Machine")) }
if($mode -eq 'update'){
  mkdir C:\out -Force | Out-Null
  curl.exe -sL -o C:\out\old.msi https://github.com/valginer0/PGVectorRAGIndexer/releases/download/v2.17.8/PGVectorRAGIndexer.msi
  Start-Process msiexec -ArgumentList '/i C:\out\old.msi /qn' -Wait
  $env:WSL_UTF8=$null
  & $py -u .github\first-install\drive.py "$PWD\windows_installer" fixed
  FreshPath
  foreach($n in 1..40){ if("$(curl.exe -s -m 5 http://localhost:8000/health)" -match '"status":"healthy"'){ break }; sleep 10 }
  curl.exe -s -m 300 -F "file=@$app\demo_corpus\README.md" http://localhost:8000/api/v1/upload-and-index; ''
  Look 'BEFORE THE UPDATE (2.17.8)'
}
$u='https://github.com/valginer0/PGVectorRAGIndexer/releases/download/v2.17.9/PGVectorRAGIndexer.msi'
mkdir C:\out -Force | Out-Null
curl.exe -sL -o C:\out\s.msi $u
"SHA256 " + (Get-FileHash C:\out\s.msi).Hash
$s=Get-AuthenticodeSignature C:\out\s.msi; "MSI signature: $($s.Status) | $($s.StatusMessage)"; $s.SignerCertificate | fl Subject,Issuer,NotAfter; "timestamp: $($s.TimeStamperCertificate.Subject)"
$st=Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin\*\x64\signtool.exe' | select -last 1; & $st verify /pa /all C:\out\s.msi
$p=Start-Process msiexec -ArgumentList '/i C:\out\s.msi /qn' -Wait -PassThru; "msiexec exit $($p.ExitCode)"
$exe='C:\Program Files\PGVectorRAGIndexer\PGVectorRAGIndexer-Setup.exe'; "setup program: $(Test-Path $exe), signature $((Get-AuthenticodeSignature $exe).Status)"
dir C:\Users\Public\Desktop,"$env:USERPROFILE\Desktop" -EA 0 | select Name
if($env:SIGONLY){ exit 0 }
if($mode -eq 'fixed'){
  (Get-Content windows_installer\installer_logic.py -Raw -Encoding utf8).Replace('DEFAULT_REPO_REF = "main"','DEFAULT_REPO_REF = "v2.17.9"') | Set-Content windows_installer\installer_logic.py -Encoding utf8
  $env:PYTHONUTF8='1'; & $py -m pip install -q pyinstaller; cd windows_installer; & $py build_installer.py 2>&1 | select -last 6; cd ..; $env:PYTHONUTF8=$null
  $built=Get-ChildItem . -Recurse -Filter PGVectorRAGIndexer-Setup.exe | select -first 1; "built $($built.FullName) $($built.Length)"
  Copy-Item $built.FullName $exe -Force }
$env:WSL_UTF8=$null
& $py -u .github\first-install\gui_drive.py $(if($mode -eq 'update'){'update'})
FreshPath
if($mode -eq 'update'){ Look 'AFTER THE UPDATE'; Messy; Get-Content "$env:APPDATA\PGVectorRAGIndexer\logs\desktop.log" -Tail 15; exit 0 }
$app="$env:USERPROFILE\PGVectorRAGIndexer"; "version $(Get-Content $app\VERSION)"; "app python: $(& "$app\venv-windows\Scripts\python.exe" -V)"
foreach($n in 1..40){ $h="$(curl.exe -s -m 5 http://localhost:8000/health)"; if($h -match '"status":"healthy"'){ "healthy after $($n*10)s"; break }; sleep 10 }
$h
foreach($d in Get-ChildItem "$app\demo_corpus","$app\samples","$app\documents" -Recurse -File -EA 0 | ? Extension -in '.txt','.md','.pdf','.docx','.xlsx','.pptx' | select -first 6){ $d.Name; (curl.exe -s -m 300 -F "file=@$($d.FullName)" http://localhost:8000/api/v1/upload-and-index | Out-String) -replace '(?s)^(.{250}).*','$1' }
foreach($q in 'payment terms','What is the corpus for?'){ @{query=$q;top_k=2}|ConvertTo-Json -Compress | Set-Content q.json
  (curl.exe -s -m 120 -H 'Content-Type: application/json' -d '@q.json' http://localhost:8000/api/v1/search | Out-String) -replace '(?s)^(.{700}).*','$1' }
Messy
exit 0
