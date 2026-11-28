# source me: account id / relay KV ns from the rewind-take-two work files (not copied here)
W=/home/jade/Documents/1-music-shipped/rewind-take-two/work
export CF_ACCOUNT_ID=${CF_ACCOUNT_ID:-$(awk '{print $1; exit}' $W/cf_account_id.txt)}
export GEN_KV_NS=${GEN_KV_NS:-$(awk '{print $1; exit}' $W/gen_kv_ns.txt)}
export PY=/home/jade/Documents/halys-video/.venv/bin/python
