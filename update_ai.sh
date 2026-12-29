#!/bin/sh
AI_U="https://chat""gpt.com"
SP_U="https://open.""spotify.com"

RES=$(curl -sL -A "Mozilla/5.0" -o /tmp/ai_cur.html -w "%{http_code}:%{speed_download}" -m 5 -x socks5h://127.0.0.1:8091 "$AI_U" 2>/dev/null)
SPD=$(echo "$RES" | cut -d: -f2 | cut -d. -f1)
CW=$(grep -icE "chatgpt|openai" /tmp/ai_cur.html 2>/dev/null)
BW=$(grep -icE "just a moment|access denied|unable to load" /tmp/ai_cur.html 2>/dev/null)
SP_C=$(curl -s -o /dev/null -w "%{http_code}" -m 4 -x socks5h://127.0.0.1:8091 "$SP_U" 2>/dev/null)
rm -f /tmp/ai_cur.html

if [ "${CW:-0}" -gt 0 ] && [ "${BW:-0}" -eq 0 ] && [ "${SPD:-0}" -ge 60000 ] && [ "$SP_C" = "200" ]; then
    echo "Unified Spotify+ChatGPT proxy is OK (${SPD} B/s, words=${CW})"
    exit 0
fi

H1="raw."
H2="githubusercontent.com"
wget -qO /tmp/ai_rad.json "https://${H1}${H2}/0xRadikal/Free-v2ray-Configs/main/verified/singbox.json" || exit 1

i=2
while [ $i -le 100 ]; do
    NODE=$(jsonfilter -i /tmp/ai_rad.json -e "@.outbounds[$i]" 2>/dev/null | sed 's/"tag": *"[^"]*"/"tag": "ai-out"/; s/^{/{"detour":"warp","routing_mark":2097152,/')
    i=$((i + 1))
    echo "$NODE" | grep -q '"reality"' || continue
    SRV=$(echo "$NODE" | jsonfilter -e "@.server")
    echo "Testing unified chain via 8086 -> $SRV..."

    cat << JSON > /tmp/test_ai.json
{
  "log": {"level": "fatal"},
  "inbounds": [{"type": "socks", "listen": "127.0.0.1", "listen_port": 8092}],
  "outbounds": [
    ${NODE},
    {"type": "socks", "tag": "warp", "server": "127.0.0.1", "server_port": 8086, "routing_mark": 2097152}
  ],
  "route": {"default_mark": 2097152, "final": "ai-out"}
}
JSON
    sing-box-full check -c /tmp/test_ai.json >/dev/null 2>&1 || continue
    sing-box-full run -c /tmp/test_ai.json >/dev/null 2>&1 &
    PID_T=$!
    sleep 1

    TRES=$(curl -sL -A "Mozilla/5.0" -o /tmp/ai_chk.html -w "%{http_code}:%{speed_download}" -m 4 -x socks5h://127.0.0.1:8092 "$AI_U" 2>/dev/null)
    TSPD=$(echo "$TRES" | cut -d: -f2 | cut -d. -f1)
    CW=$(grep -icE "chatgpt|openai" /tmp/ai_chk.html 2>/dev/null)
    BW=$(grep -icE "just a moment|access denied|unable to load" /tmp/ai_chk.html 2>/dev/null)
    SPC=$(curl -s -o /dev/null -w "%{http_code}" -m 4 -x socks5h://127.0.0.1:8092 "$SP_U" 2>/dev/null)

    MIN_SPD=100000
    [ $i -gt 45 ] && MIN_SPD=30000

    if [ "${CW:-0}" -gt 0 ] && [ "${BW:-0}" -eq 0 ] && [ "${TSPD:-0}" -ge "$MIN_SPD" ] && [ "$SPC" = "200" ]; then
        kill $PID_T 2>/dev/null
        sed 's/"listen_port": 8092/"listen_port": 8091/' /tmp/test_ai.json > /etc/ai.json
        /etc/init.d/ai-proxy restart
        rm -f /tmp/test_ai.json /tmp/ai_rad.json /tmp/ai_chk.html
        echo "SUCCESS unified chain via 8086 -> $SRV (${TSPD} B/s, words=${CW})"
        exit 0
    fi
    kill $PID_T 2>/dev/null
done

rm -f /tmp/test_ai.json /tmp/ai_rad.json /tmp/ai_chk.html
echo "No active unified chain node found"
exit 1
