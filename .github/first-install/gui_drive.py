"""Run the installer's own code as on a new computer; a restart is played by starting it again."""
import sys, os, re, time, subprocess, winreg
def sh(c, t=60):
    p = subprocess.Popen(c, shell=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try: b, code = p.communicate(timeout=t)[0], p.returncode
    except subprocess.TimeoutExpired:
        subprocess.run(f'taskkill /T /F /PID {p.pid}', shell=True, capture_output=True)
        b, code = p.communicate()[0], 'TIMEOUT'
    return code, (b.decode('utf-16-le', 'replace') if b'\0' in b else b.decode('utf-8', 'replace')).strip()[-6000:]
UPDATE = len(sys.argv) > 1
sysenv = r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'
# PATH as Windows 11 has it before anything is installed
clean = {(winreg.HKEY_LOCAL_MACHINE, sysenv): r'%SystemRoot%\system32;%SystemRoot%;%SystemRoot%\System32\Wbem;%SYSTEMROOT%\System32\WindowsPowerShell\v1.0\;%SYSTEMROOT%\System32\OpenSSH\\'[:-1],
         (winreg.HKEY_CURRENT_USER, 'Environment'): r'%USERPROFILE%\AppData\Local\Microsoft\WindowsApps;'}
if not UPDATE:
    print('stop docker service', sh('net stop docker'))
    sysenv = r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'
    git = r'C:\Program Files\Git\unins000.exe'
    if os.path.exists(git): print('remove git', sh(f'"{git}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART', 150)); time.sleep(5)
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

import ctypes, base64
from ctypes import wintypes as W
u = ctypes.windll.user32; g = ctypes.windll.gdi32; u.SetProcessDPIAware()
EXE = r'C:\Program Files\PGVectorRAGIndexer\PGVectorRAGIndexer-Setup.exe'
t0 = time.time()
def say(*a): print(f'{time.time()-t0:6.0f}s', *a, flush=True)
def shot(tag):
    ps = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;$b=[Windows.Forms.Screen]::PrimaryScreen.Bounds;"
          "$m=New-Object Drawing.Bitmap $b.Width,$b.Height;[Drawing.Graphics]::FromImage($m).CopyFromScreen(0,0,0,0,$m.Size);$m.Save('C:\\s.jpg',[Drawing.Imaging.ImageFormat]::Jpeg)")
    subprocess.run(['powershell', '-Command', ps], stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    say('SHOT', tag); print('IMG:' + base64.b64encode(open(r'C:\s.jpg', 'rb').read()).decode(), flush=True)
u.GetDC.restype = W.HDC; u.FindWindowW.restype = W.HWND; u.FindWindowW.argtypes = [W.LPCWSTR, W.LPCWSTR]
u.GetWindowRect.argtypes = [W.HWND, ctypes.POINTER(W.RECT)]; u.GetWindow.restype = W.HWND; u.GetWindow.argtypes = [W.HWND, W.UINT]
g.GetPixel.argtypes = [W.HDC, ctypes.c_int, ctypes.c_int]; u.SetForegroundWindow.argtypes = [W.HWND]; u.SetWindowPos.argtypes = [W.HWND, W.HWND] + [ctypes.c_int]*4 + [W.UINT]
CB = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM); u.EnumChildWindows.argtypes = [W.HWND, CB, W.LPARAM]; u.IsWindowVisible.argtypes = [W.HWND]
def rect(h): r = W.RECT(); u.GetWindowRect(h, ctypes.byref(r)); return r.left, r.top, r.right, r.bottom
def button():
    """The Install / Resume / Launch App button: second from the right in the bottom row."""
    top = u.FindWindowW(None, 'PGVectorRAGIndexer Setup')
    if not top: return None
    u.SetWindowPos(top, -1, 0, 0, 0, 0, 0x13)
    found = []
    def each(h, _):
        r = rect(h)
        if u.IsWindowVisible(h) and not u.GetWindow(h, 5) and 25 < r[3]-r[1] < 90 and 50 < r[2]-r[0] < 300: found.append(r)
        return True
    u.EnumChildWindows(top, CB(each), 0)
    if not found: return None
    low = max(r[3] for r in found); row = sorted((r for r in found if r[3] > low - 15), reverse=True)
    return (top, row[1]) if len(row) > 1 else (top, row[0])
def colour(r): c = g.GetPixel(u.GetDC(None), r[0]+4, r[1]+4); return '#%02x%02x%02x' % (c & 255, c >> 8 & 255, c >> 16 & 255)
def click():
    top, r = button(); u.SetForegroundWindow(top); time.sleep(1)
    u.SetCursorPos((r[0]+r[2])//2, (r[1]+r[3])//2); time.sleep(.5); u.mouse_event(2, 0, 0, 0, 0); time.sleep(.1); u.mouse_event(4, 0, 0, 0, 0)
    time.sleep(1); u.SetCursorPos(5, 5)
def resume_task(): return sh('schtasks /query /tn PGVectorRAGIndexer_Resume')[0] == 0
def near(a, b): return all(abs(int(a[i:i+2], 16) - int(b[i:i+2], 16)) < 12 for i in (1, 3, 5))
RD = r'set "PATH=%PATH%;%LOCALAPPDATA%\Programs\Rancher Desktop\resources\resources\win32\bin"&& '
def docker(when):
    say('CONTAINERS', when); print(sh(RD + 'docker ps -a --format "{{.Names}} | {{.Image}} | {{.Status}}"')[1])
    for c in ('vector_rag_db', 'vector_rag_app'): print(c, sh(RD + f'docker logs --tail 12 {c}')[1])
def setup_log():
    """Copy what the setup window wrote, as Ctrl+A, Ctrl+C."""
    l, t, r, b = rect(button()[0]); u.SetForegroundWindow(button()[0]); time.sleep(.5)
    u.SetCursorPos(l + 200, t + 360); u.mouse_event(2, 0, 0, 0, 0); u.mouse_event(4, 0, 0, 0, 0); time.sleep(.5)
    for k in (0xBF, 0x43):   # Tk selects all with Ctrl+/
        u.keybd_event(17, 0, 0, 0); u.keybd_event(k, 0, 0, 0); u.keybd_event(k, 0, 2, 0); u.keybd_event(17, 0, 2, 0); time.sleep(1)
    r = subprocess.run(['powershell', '-Command', '[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard'], capture_output=True, stdin=subprocess.DEVNULL).stdout.decode('utf-8', 'replace')
    lines = [x for x in r.splitlines() if x.strip() and not re.search(r'(Downloading|Extracting|Waiting|Verifying Checksum|Pulling fs layer|Download complete|Pull complete|Pulling)\b', x)]
    print(f'SETUP LOG ({len(r.splitlines())} lines)'); print('\n'.join(lines[-90:]).encode('ascii', 'replace').decode(), flush=True)
WS = 'wsl --distribution rancher-desktop --exec '
def poll():
    """From the moment Docker answers: can a path be translated, as Rancher Desktop does it?"""
    last = None
    while True:
        time.sleep(20)
        if last is None and sh(RD + 'docker ps', 40)[0] != 0: continue
        t = time.time(); r = sh(WS + r'/bin/wslpath -a -u C:\Users\runneradmin', 60); dt = time.time() - t
        if r != last or dt > 4: say('WSLPATH', r, f'{dt:.1f}s')
        last = r
def diagnose():
    say('DIAGNOSIS')
    print(sh(r'findstr /i "munge translate bind volume error" "%LOCALAPPDATA%\rancher-desktop\logs\docker.log"')[1][-3000:])
done = False
import threading; threading.Thread(target=poll, daemon=True).start()
for start in range(1, 6):
    print(f'\n===== start {start} =====', flush=True)
    v = []
    for root, key in clean:   # A restart gives every program a fresh, complete PATH
        with winreg.OpenKey(root, key) as k: v.append(os.path.expandvars(winreg.QueryValueEx(k, 'Path')[0]))
    os.environ['PATH'] = ';'.join(v)
    if start == 1: subprocess.Popen([EXE], cwd=os.path.dirname(EXE))
    else:
        print(sh('powershell -c "(Get-ScheduledTask PGVectorRAGIndexer_Resume).Actions | fl Execute,Arguments"')[1])
        code, out = sh('schtasks /run /tn PGVectorRAGIndexer_Resume'); say('task run', code, out); time.sleep(25)
        if not button(): say('the task did not open the window; opening it directly'); subprocess.Popen([EXE], cwd=os.path.dirname(EXE))
    for _ in range(30):
        time.sleep(3)
        if button(): break
    time.sleep(3)
    if not button(): say('NO SETUP WINDOW'); shot('no window'); break
    say('window open, button', colour(button()[1])); shot(f'start {start}')
    sh('schtasks /delete /f /tn PGVectorRAGIndexer_Resume'); click(); began = pic = time.time(); outcome = None
    while time.time() - began < 2100:
        time.sleep(5)
        if resume_task(): time.sleep(8); outcome = 'RESTART ASKED'; break
        b = button()
        if b is None: outcome = 'WINDOW GONE OR HIDDEN'; break
        c = colour(b[1])
        if near(c, '#00d4aa'): outcome = 'COMPLETE'; break
        if near(c, '#e94560'): outcome = 'FAILED'; break
        if time.time() - pic > 240: pic = time.time(); shot('progress, button ' + c)
    say(outcome or 'TIME LIMIT'); shot(str(outcome))
    if outcome == 'RESTART ASKED':
        sh('taskkill /F /IM PGVectorRAGIndexer-Setup.exe'); sh('shutdown /a'); continue
    if outcome in ('COMPLETE', 'FAILED'):
        done = outcome == 'COMPLETE'; docker('at the end of the setup'); setup_log()
        if 'vector_rag_app' not in sh(RD + 'docker ps')[1]: diagnose()
        b = button(); click(); time.sleep(45); shot('after Launch App'); docker('after Launch App')
        for name in ('Start Containers?', 'Usage Log'):
            h = u.FindWindowW(None, name); say(name, bool(h))
            if h:
                u.SetForegroundWindow(h); time.sleep(1); u.keybd_event(13, 0, 0, 0); u.keybd_event(13, 0, 2, 0); time.sleep(3)
                if name.startswith('Start'): time.sleep(150); shot('after Yes'); docker('after Yes')
        time.sleep(20); shot('at last')
    break
print('INSTALLED FROM THE PUBLISHED FILE:', done)
for c in ('wsl -l -v', r'set PATH=%PATH%;%LOCALAPPDATA%\Programs\Rancher Desktop\resources\resources\win32\bin&& docker ps', 'curl -s http://localhost:8000/health'): print(c, sh(c))
