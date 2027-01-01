#!/bin/bash
# mode: published | fixed. An administrator who must type a password, no Homebrew, no other Python.
mode=$1
curl -fsSL -o /tmp/install.command https://github.com/valginer0/PGVectorRAGIndexer/releases/download/v2.17.8/install.command
cp installer.sh /tmp/fixed.sh; chmod 644 /tmp/fixed.sh
sudo sysadminctl -addUser customer -password 'Shop-1234' -admin 2>/dev/null
echo 'customer ALL=(ALL) PASSWD: ALL' | sudo tee /etc/sudoers.d/zz-customer >/dev/null
sudo dscl . -authonly customer Shop-1234 && echo "password works"
py=$(ls -d /Library/Frameworks/Python.framework/Versions/3.1*/bin/python3.1? | head -1); echo "driver $py"
for d in /opt/homebrew /Library/Developer/CommandLineTools /Applications/Xcode*.app /usr/local/bin /Applications/Docker.app; do [ -e "$d" ] && sudo mv "$d" "$d.off"; done
sudo mkdir /usr/local/bin; sudo xcode-select -r
if [ $mode = fixed ]; then "$py" .github/first-install/mac_drive.py 1500 "bash /tmp/fixed.sh --release-tag v2.17.8 --no-run"
else "$py" .github/first-install/mac_drive.py 1000 "bash /tmp/install.command --no-run"; fi
A=/Users/customer/PGVectorRAGIndexer
sudo -u customer -H bash -c "cd $A && venv/bin/python -V && QT_QPA_PLATFORM=offscreen venv/bin/python -c 'import desktop_app.main; print(\"app loads\")'"
ls -d /Applications/Docker*; exit 0
