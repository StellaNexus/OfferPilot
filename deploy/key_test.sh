#!/usr/bin/env bash
set +e
code=$(curl -s -m 40 -o /tmp/ds.json -w '%{http_code}' https://api.deepseek.com/chat/completions \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer ${DEEPSEEK_API_KEY:-YOUR_API_KEY}" \
  -d '{"model":"deepseek-chat","messages":[{"role":"user","content":"ping"}],"max_tokens":2}')
echo "HTTP:$code"
head -c 400 /tmp/ds.json
echo
