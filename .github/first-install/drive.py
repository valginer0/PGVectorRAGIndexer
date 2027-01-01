"""Run the installer's own code as on a new computer; a restart is played by starting it again."""
import sys, os, re, time, subprocess, winreg
src, mode = sys.argv[1], sys.argv[2]
def sh(c, t=60):
    p = subprocess.Popen(c, shell=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try: b, code = p.communicate(timeout=t)[0], p.returncode
    except subprocess.TimeoutExpired:
        subprocess.run(f'taskkill /T /F /PID {p.pid}', shell=True, capture_output=True)
        b, code = p.communicate()[0], 'TIMEOUT'
    return code, (b.decode('utf-16-le', 'replace') if b'\0' in b else b.decode('utf-8', 'replace')).strip()[-1500:]
import threading
last = [time.time()]
def watchdog():
    """If nothing is reported for 4 minutes, show what runs and stop it, as a customer never could."""
    while True:
        time.sleep(10)
        if time.time() - last[0] > 240:
            q = f"$all=Get-CimInstance Win32_Process; function T($i,$d){{ $all | ? ParentProcessId -eq $i | % {{ ' '*$d + $_.ProcessId + ' ' + $_.CommandLine; T $_.ProcessId ($d+2) }} }}; T {os.getpid()} 0"
            r = subprocess.run(['powershell', '-Command', q], capture_output=True, stdin=subprocess.DEVNULL)
            out = r.stdout.decode('utf-8', 'replace')
            print('!!!!! NO PROGRESS FOR 4 MINUTES. Running:\n' + out, flush=True)
            for line in out.splitlines():
                w = line.split()
                if len(line) and not line.startswith(' ') and w and w[0].isdigit() and 'Get-CimInstance Win32_Process;' not in line:
                    subprocess.run(['taskkill', '/T', '/F', '/PID', w[0]], capture_output=True)
            last[0] = time.time()
threading.Thread(target=watchdog, daemon=True).start()
print('stop docker service', sh('net stop docker'))
sysenv = r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'
git = r'C:\Program Files\Git\unins000.exe'
if os.path.exists(git): print('remove git', sh(f'"{git}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART', 150)); time.sleep(5)
# PATH as Windows 11 has it before anything is installed
clean = {(winreg.HKEY_LOCAL_MACHINE, sysenv): r'%SystemRoot%\system32;%SystemRoot%;%SystemRoot%\System32\Wbem;%SYSTEMROOT%\System32\WindowsPowerShell\v1.0\;%SYSTEMROOT%\System32\OpenSSH\\'[:-1],
         (winreg.HKEY_CURRENT_USER, 'Environment'): r'%USERPROFILE%\AppData\Local\Microsoft\WindowsApps;'}
for (root, key), new in clean.items():
    with winreg.OpenKey(root, key, 0, winreg.KEY_ALL_ACCESS) as k:
        try: print('PATH was', str(winreg.QueryValueEx(k, 'Path'))[:300])
        except OSError: print('PATH was missing')
        winreg.SetValueEx(k, 'Path', 0, winreg.REG_EXPAND_SZ, new)
os.environ['PATH'] = os.path.expandvars(';'.join(clean.values()))
for exe in (r'C:\Windows\System32\docker.exe', r'C:\Program Files\Docker\docker.exe', r'C:\ProgramData\chocolatey\bin\docker.exe', r'C:\Program Files\Docker\dockerd.exe'):
    if os.path.exists(exe): os.rename(exe, exe + '.off'); print('hid', exe)
for t in ('docker', 'git', 'python', 'winget', 'wsl'): print(t, sh('where ' + t))
print('wsl --status', sh('wsl --status', 30), flush=True)
print('wsl --status raw', subprocess.run('wsl --status', shell=True, capture_output=True, stdin=subprocess.DEVNULL).stdout[:60], flush=True)
sys.path.insert(0, src)
import installer_logic as L
L.Installer.DEFAULT_REPO_REF = 'v2.17.7'
if mode == 'published-past-bios': L.Installer._check_virtualization_enabled = lambda self: True
t0 = time.time()
def log(m, level='info'):
    last[0] = time.time(); print(f'{time.time()-t0:6.0f}s {level[:4]:4} {m}'.encode('ascii', 'replace').decode(), flush=True)
for start in range(1, 6):
    print(f'\n===== start {start} =====', flush=True)
    if start > 1:  # A restart gives every program a fresh, complete PATH
        v = []
        for root, key in clean:
            with winreg.OpenKey(root, key) as k: v.append(os.path.expandvars(winreg.QueryValueEx(k, 'Path')[0]))
        os.environ['PATH'] = ';'.join(v)
    i = L.Installer(); ok = i.run(lambda s, m: log(f'-- step {s.number}: {m}'), log)
    print('result', ok, 'restart asked:', i.reboot_required, 'bios message:', i.virtualization_failed, flush=True)
    if not i.reboot_required: break
    print('wsl --status', sh('wsl --status')); print('task', sh('schtasks /query /tn PGVectorRAGIndexer_Resume')[0])
    if mode == 'published-past-bios' and start == 3: break
for c in (r'dir %APPDATA%\rancher-desktop %LOCALAPPDATA%\rancher-desktop /b', r'powershell -c "Get-Content $env:LOCALAPPDATA\rancher-desktop\logs\background.log -Tail 25"', 'wsl -l -v', 'docker ps', 'curl -s http://localhost:8000/health'): print(c, sh(c))
sys.exit(0)
