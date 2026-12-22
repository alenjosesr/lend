#!/bin/bash
# Gets this Mac's internet back after Lend or its tests.
#
#   scripts/revive-network.sh          stop Lend, clear the address cache, restart Wi-Fi, then check
#   scripts/revive-network.sh --check  only check; changes nothing
#
# It never changes proxy settings or the VPN, and never touches company security software.

check_only=false
[ "$1" = "--check" ] && check_only=true

say() { printf '\n\033[1m%s\033[0m\n' "$1"; }
ok() { printf '  \033[32mok\033[0m   %s\n' "$1"; }
bad() { printf '  \033[31mFAIL\033[0m %s\n' "$1"; }

wifi=$(networksetup -listallhardwareports | awk '/Wi-Fi/{getline; print $2; exit}')

if ! $check_only; then
    say "1. Stopping Lend and its test, if they're running"
    lend_dir="$(cd "$(dirname "$0")/.." && pwd)"
    [ -x "$lend_dir/.venv/bin/lend" ] && "$lend_dir/.venv/bin/lend" quit --yes >/dev/null 2>&1
    pkill -u "$USER" -f 'lend engine' 2>/dev/null
    pkill -u "$USER" -f 'spike/phase0/phase0.py' 2>/dev/null
    ok "Done"

    say "2. Clearing the Mac's address cache (asks for your Mac password)"
    sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder && ok "Cleared"

    say "3. Restarting Wi-Fi"
    networksetup -setairportpower "$wifi" off
    sleep 3
    networksetup -setairportpower "$wifi" on
    printf '  waiting for Wi-Fi'
    for _ in $(seq 1 20); do
        route -n get default >/dev/null 2>&1 && break
        printf '.'
        sleep 1
    done
    echo
fi

say "Checking"
if pgrep -u "$USER" -f 'lend engine|spike/phase0/phase0.py' >/dev/null; then
    bad "Lend or its test is still running. Run: lend quit --yes"
else
    ok "Lend isn't running"
fi

if scutil --proxy | grep -qE '(HTTP|HTTPS|ProxyAutoConfig)Enable : 1'; then
    bad "This Mac has a proxy set. Lend never sets one; check System Settings → Network → Wi-Fi → Details → Proxies"
else
    ok "No proxy set on this Mac"
fi

gateway=$(route -n get default 2>/dev/null | awk '/gateway/{print $2}')
if [ -n "$gateway" ] && ping -c1 -t3 "$gateway" >/dev/null 2>&1; then ok "Router answers"; else bad "Router doesn't answer: check Wi-Fi"; fi
if ping -c1 -t3 1.1.1.1 >/dev/null 2>&1; then ok "Internet answers"; else bad "Internet doesn't answer"; fi

filter_problem=false
for name in example.com claude.ai api.anthropic.com api.github.com; do
    if [ -n "$(perl -e 'alarm 6; exec @ARGV' dscacheutil -q host -a name "$name" 2>/dev/null | grep -m1 address)" ]; then
        ok "Finds $name"
    elif [ -n "$(dig +time=3 +tries=1 "@$gateway" "$name" +short 2>/dev/null)" ]; then
        bad "Can't find $name, but the router can: a filter on this Mac is blocking the lookup"
        filter_problem=true
    else
        bad "Can't find $name anywhere"
    fi
done

if $filter_problem; then
    say "What to do"
    echo "  Lookups are stuck inside the company's Cisco Secure Client. Disconnect the VPN in"
    echo "  Cisco Secure Client and connect again. If names still fail, ask your IT team."
fi

say "On your phone"
echo "  If its internet doesn't work: Settings → Wi-Fi → ⓘ → Configure Proxy → Off → Save."
