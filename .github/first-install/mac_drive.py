"""Type at the installer like a person: answers a password question, prints what appears."""
import os, pty, re, select, subprocess, sys, time
limit, cmd = int(sys.argv[1]), sys.argv[2]
pid, fd = pty.fork()
if pid == 0:
    os.execvp('sudo', ['sudo', '-u', 'customer', '-H', 'env', '-i', 'HOME=/Users/customer', 'USER=customer', 'LOGNAME=customer',
              'SHELL=/bin/zsh', 'TERM=xterm', 'PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin', 'bash', '-c', 'cd; ' + cmd])
t0 = tick = time.time(); buf = ''; seen = None
def out(*a): print(f'{time.time()-t0:5.0f}s', *a, flush=True)
while True:
    if select.select([fd], [], [], 5)[0]:
        try: data = os.read(fd, 65536)
        except OSError: break
        if not data: break
        buf += re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', data.decode('utf-8', 'replace'))
        if re.search(r'assword[^\r\n]*: ?$', buf.split('\n')[-1].split('\r')[-1]):
            out('ASKED:', buf[-80:].replace('\r', ' ').strip(), '-> typing the password'); buf = ''
            time.sleep(1); os.write(fd, b'Shop-1234\n')
        parts = re.split(r'[\r\n]+', buf); buf = parts.pop()
        for line in parts:
            key = re.sub(r'^\s*[|/\\-] (?=[A-Z])', '', line).strip()
            if key and key != seen and not re.match(r'(remote: )?(Counting|Compressing|Receiving|Resolving|Updating)', key): out(key)
            if key: seen = key
    if time.time() - tick > 60:
        tick = time.time()
        ps = subprocess.run("ps -axo user,etime,command | grep -iE 'brew|softwareupdate|sudo|curl|uv |git |installer|/tmp/' | grep -vE 'grep|mac_drive|runner |Runner|sleep' | cut -c1-170 | tail -12", shell=True, capture_output=True, text=True).stdout
        out('--- running:\n' + ps)
    if time.time() - t0 > limit:
        out('TIME LIMIT'); subprocess.run(['sudo', 'pkill', '-9', '-u', 'customer']); break
