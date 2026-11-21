#!/bin/sh
# Regenerates the public test certificates in this directory with OpenSSL 3.4+.
# Private keys live in a temporary directory and are deleted afterwards;
# only certificates are written here.
set -eu
OUT=$(cd "$(dirname "$0")" && pwd)
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
cd "$WORK"

rsa() { openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$1.key" 2>/dev/null; }
ec() { openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:"$2" -out "$1.key"; }

# root: self-signed CA. Args: name subject not_before not_after [extra -addext args]
root() {
  n=$1; subj=$2; nb=$3; na=$4; shift 4
  openssl req -x509 -new -key "$n.key" -subj "$subj" -sha384 \
    -not_before "$nb" -not_after "$na" \
    -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" \
    "$@" -out "$n.pem"
}

# sign: issue a certificate. Args: name subject issuer not_before not_after extfile-content
sign() {
  n=$1; subj=$2; iss=$3; nb=$4; na=$5; ext=$6
  openssl req -new -key "$n.key" -subj "$subj" -out "$n.csr"
  printf '%s\n' "$ext" > "$n.ext"
  openssl x509 -req -in "$n.csr" -CA "$iss.pem" -CAkey "$iss.key" -sha256 \
    -not_before "$nb" -not_after "$na" -extfile "$n.ext" -out "$n.pem" 2>/dev/null
}

CA_EXT='basicConstraints=critical,CA:TRUE
keyUsage=critical,keyCertSign,cRLSign'
LEAF_EXT='basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:leaf.example.test,DNS:*.wild.example.test,IP:192.0.2.10,IP:2001:db8::1'

# RSA chain: root -> intermediate (pathlen 0) -> leaf
rsa root; rsa inter; rsa leaf
root root "/O=Sentinel Test/CN=Sentinel RSA Root" 20250101000000Z 20500101000000Z
sign inter "/O=Sentinel Test/CN=Sentinel RSA Intermediate" root 20250101000000Z 20450101000000Z \
  "basicConstraints=critical,CA:TRUE,pathlen:0
keyUsage=critical,keyCertSign,cRLSign"
sign leaf "/O=Sentinel Test/CN=leaf.example.test" inter 20260101000000Z 20400101000000Z "$LEAF_EXT"
cat leaf.pem inter.pem root.pem > "$OUT/rsa_chain.pem"

# ECDSA chain: P-384 root -> P-256 leaf
ec ecroot P-384; ec ecleaf P-256
root ecroot "/O=Sentinel Test/CN=Sentinel EC Root" 20250101000000Z 20500101000000Z
openssl req -new -key ecleaf.key -subj "/CN=ec.example.test" -out ecleaf.csr
printf '%s\n' "basicConstraints=critical,CA:FALSE
subjectAltName=DNS:ec.example.test" > ecleaf.ext
openssl x509 -req -in ecleaf.csr -CA ecroot.pem -CAkey ecroot.key -sha384 \
  -not_before 20260101000000Z -not_after 20400101000000Z -extfile ecleaf.ext -out ecleaf.pem 2>/dev/null
cat ecleaf.pem ecroot.pem > "$OUT/ec_chain.pem"

# Expired leaf under the RSA intermediate
rsa old
sign old "/CN=old.example.test" inter 20250101000000Z 20250601000000Z \
  "basicConstraints=critical,CA:FALSE
subjectAltName=DNS:old.example.test"
cat old.pem inter.pem root.pem > "$OUT/expired_chain.pem"

# Leaf whose issuer is not a CA (signed by the RSA leaf key)
rsa rogue
sign rogue "/CN=rogue.example.test" leaf 20260101000000Z 20400101000000Z \
  "basicConstraints=critical,CA:FALSE
subjectAltName=DNS:rogue.example.test"
cat rogue.pem leaf.pem inter.pem root.pem > "$OUT/non_ca_issuer.pem"

# Path length violation: root -> inter (pathlen 0) -> sub CA -> leaf
rsa sub; rsa deep
sign sub "/CN=Sentinel Sub CA" inter 20250101000000Z 20450101000000Z "$CA_EXT"
sign deep "/CN=deep.example.test" sub 20260101000000Z 20400101000000Z \
  "basicConstraints=critical,CA:FALSE
subjectAltName=DNS:deep.example.test"
cat deep.pem sub.pem inter.pem root.pem > "$OUT/pathlen_chain.pem"

openssl x509 -in leaf.pem -outform DER -out "$OUT/leaf.der"
echo "fixtures written to $OUT"
