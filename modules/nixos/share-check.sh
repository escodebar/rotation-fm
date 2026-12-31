# The share's test, run by share-check.nix: share-check.sh <smb.conf>
# <smb.conf allowing only 10.0.0.0/8> <password script>
set -Eeu
trap 'echo "--- smbd says:"; cat "$work"/*/smbd.log 2>/dev/null | tail -40' ERR
smbd_pid=
trap '[ -z "$smbd_pid" ] || kill $smbd_pid 2>/dev/null || true' EXIT # however the test ends
local_conf=$1 elsewhere_conf=$2 password_script=$3
me=$(id -un)
work=$TMPDIR/share
mkdir -p "$work"
# A port nobody listens on: the build may share the machine's network.
port=
for candidate in $(seq 4450 4550); do
  if ! (exec 3<>/dev/tcp/127.0.0.1/$candidate) 2>/dev/null; then port=$candidate; break; fi
done

# The module's smb.conf, for this build: its user is whoever runs it, its
# folder and Samba's own files in the temporary folder, on port 4450.
unprivileged() {
  # (Without its "invalid users=root": the build may run as root.)
  sed -e "s|rotation-fm|$me|g" -e "s|path=.*|path=$work/incoming|" -e "/^invalid users=/d" "$1" > "$work/$2.conf"
  cat >> "$work/$2.conf" <<CONF
[global]
smb ports=$port
interfaces=lo
bind interfaces only=yes
private dir=$work/$2/private
lock directory=$work/$2/lock
state directory=$work/$2/state
cache directory=$work/$2/cache
pid directory=$work/$2
ncalrpc dir=$work/$2/ncalrpc
log file=$work/$2/log
CONF
  mkdir -p "$work/$2"/{private,lock,state,cache,ncalrpc}
}
unprivileged "$local_conf" local
unprivileged "$elsewhere_conf" elsewhere
mkdir -p "$work/incoming"

# Twice: the share starts again after the password changed.
printf 'the old password' > "$work/password"
"$password_script" "$me" "$work/password" -s "$work/local.conf"
printf 'the password' > "$work/password"
"$password_script" "$me" "$work/password" -s "$work/local.conf"

# smbd in its own process group: stopping, it signals its whole group. Its
# port opens before it can serve: it says when it's ready (debug level 2).
serve() {
  conf=$work/$1.conf
  smbd --foreground --debug-stdout -d 2 -s "$conf" > "$work/$1/smbd.log" 2>&1 &
  smbd_pid=$!
  for _ in $(seq 150); do
    if grep -q "waiting for connections" "$work/$1/smbd.log"; then return; fi
    if ! kill -0 $smbd_pid 2>/dev/null; then cat "$work/$1/smbd.log"; echo "smbd did not start"; exit 1; fi
    sleep 0.2
  done
  echo "smbd was not ready in 30 seconds"; exit 1
}
stop() {
  kill $smbd_pid
  wait $smbd_pid 2>/dev/null || true
  smbd_pid=
}
client() { smbclient -s "$conf" -p $port //127.0.0.1/incoming -m SMB3 "$@"; }
check() { echo "- $1"; }
echo "smbd on port $port"

serve local

check "an album dropped in with the password arrives"
head -c 1000 /dev/urandom > "$work/track.flac"
client -U "$me%the password" -c 'mkdir "Metronomy - Love Letters"; put '"$work/track.flac"' "Metronomy - Love Letters/01 Track 1.flac"'
test -f "$work/incoming/Metronomy - Love Letters/01 Track 1.flac"
test "$(stat -c %U "$work/incoming/Metronomy - Love Letters/01 Track 1.flac")" = "$me"

check "Finder's hidden files stay out"
touch "$work/.DS_Store"
client -U "$me%the password" -c 'put '"$work/.DS_Store"' "Metronomy - Love Letters/.DS_Store"' || true
test ! -e "$work/incoming/Metronomy - Love Letters/.DS_Store"

check "a wrong password is refused"
refused() { ! "$@" > "$work/out" 2>&1; }
says() { grep -q "$1" "$work/out" || { cat "$work/out"; echo "expected $1"; false; }; }
refused client -U "$me%not the password" -c ls
says NT_STATUS_LOGON_FAILURE

check "the old password is refused, once changed"
refused client -U "$me%the old password" -c ls
says NT_STATUS_LOGON_FAILURE

check "guests get neither the share nor the list of shares"
refused client -N -c ls
says NT_STATUS_ACCESS_DENIED
refused smbclient -s "$conf" -p $port -N -L 127.0.0.1
says NT_STATUS_ACCESS_DENIED

check "SMB 2 is refused"
refused smbclient -s "$conf" -p $port //127.0.0.1/incoming -U "$me%the password" --option="client max protocol=SMB2_10" -c ls
says NT_STATUS_NOT_SUPPORTED

stop
serve elsewhere

check "only the networks allowed may connect"
refused client -U "$me%the password" -c ls
says NT_STATUS_INVALID_NETWORK_RESPONSE
grep -q "Denied connection from 127.0.0.1" "$work/elsewhere/smbd.log"

stop
