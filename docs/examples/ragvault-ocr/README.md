# Test OCR and document retrieval with RagVault v2.17.2

Run two synthetic PDFs through the released RagVault backend. One PDF has selectable text. The other contains one image with no text layer. Use the local REST API to check that a keyword search and a meaning-based search return the expected passages and source filenames.

## What you need

Use a Linux amd64 Docker host, including WSL2 with a working Docker backend, Bash, Compose with `!reset` and `!override` support, curl, sha256sum and Python 3. The first run needs network access to GitHub for the Compose file, GHCR for RagVault and Docker Hub for PostgreSQL. On the first indexing request the app container downloads [`sentence-transformers/all-MiniLM-L6-v2`](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) from Hugging Face. Network policy must allow `huggingface.co` and the model file hosts it redirects to, which can include `*.hf.co`. Embeddings run locally after download. The example requires no model API key. Run this in a directory containing the two linked fixtures. Use synthetic documents only.

- [Selectable-text manual](synthetic_service_manual.pdf)
- [Image-only retention scan](synthetic_scanned_retention.pdf)
- [Release and install assets](https://github.com/valginer0/PGVectorRAGIndexer/releases/tag/v2.17.2)

## Run the evaluation

Paste this block into Bash. It creates a new Compose project, binds the API to a random loopback port, leaves PostgreSQL unpublished, and uses fresh test volumes. The exit trap removes only this project's containers and volumes. Responses remain in the printed temporary directory.

```bash
bash <<'RAGVAULT_PROOF'
set -euo pipefail

fixtures=$(pwd -P)
run_dir=$(mktemp -d)
project="ragvault-proof-$(basename "$run_dir" | tr '[:upper:].' '[:lower:]-')"
printf 'Local evidence directory %s\n' "$run_dir"
cd "$run_dir"
mkdir -p documents backups data empty-license responses
cp "$fixtures/synthetic_service_manual.pdf" "$fixtures/synthetic_scanned_retention.pdf" documents/
curl -fsSL --max-time 30 \
  'https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/12599c5e0b90af454656437f043a947adf4ab52c/docker-compose.yml' \
  -o docker-compose.yml

sha256sum -c <<'CHECKSUMS'
c992ae14f6dc2e26fa4e49d5001e3158f92b714bd739220334a98d38f85ef99d  docker-compose.yml
a76c5908b545e536edee0038b856588570c4d3b8b2fa9af85cc9a715c98e68bf  documents/synthetic_scanned_retention.pdf
1ca79f1cad86798bb1dd032d1aa7f615a44e12f11a510ca778a72fe9783850da  documents/synthetic_service_manual.pdf
CHECKSUMS

cat > proof-isolation.yml <<'COMPOSE'
services:
  db:
    image: pgvector/pgvector@sha256:ccc6e83d6e35e931dc7c5def2022729d5a6c370318d099181995567ff1fb4d6b
    container_name: !reset null
    restart: "no"
    ports: !reset []
  app:
    container_name: !reset null
    restart: "no"
    image: ghcr.io/valginer0/pgvectorragindexer@sha256:05c0f24cba04db52665e5d3d124b768eae7772233de781481d2b2551a8b5f462
    environment:
      API_HOST: "0.0.0.0"
      API_PORT: "8000"
      API_REQUIRE_AUTH: "false"
    ports: !override
      - "127.0.0.1::8000"
    volumes:
      - ./empty-license:/root/.pgvector-license:ro
COMPOSE

stack() {
  docker compose --project-name "$project" -f docker-compose.yml -f proof-isolation.yml "$@"
}
stack config --quiet
trap 'stack down --volumes' EXIT
stack up -d --no-build --wait --wait-timeout 360
base="http://$(stack port app 8000)"

request() {
  local name=$1 endpoint=$2
  shift 2
  curl --noproxy '*' -fsS --max-time 120 -o "responses/$name.json" "$@" "$base$endpoint"
}
search() {
  request "$1" /search -H 'Content-Type: application/json' -d "$2"
}

request ready /ready
request manual-index /upload-and-index \
  -F file=@documents/synthetic_service_manual.pdf -F ocr_mode=skip
request scanned-index /upload-and-index \
  -F file=@documents/synthetic_scanned_retention.pdf -F ocr_mode=auto
search keyword-manual '{"query":"disconnect","top_k":1}'
search keyword-scan '{"query":"invoices","top_k":1}'
search semantic-scan '{"query":"For what duration should old billing records remain on file?","top_k":1,"source":"postgres","use_hybrid":false,"min_score":0}'

python3 - <<'PY'
import json
from pathlib import Path

def read(name):
    return json.loads(Path(f"responses/{name}.json").read_text())

assert read("ready")["status"] == "ready"
for name in ("manual-index", "scanned-index"):
    response = read(name)
    assert (response["status"], response["chunks_indexed"]) == ("success", 1), response

manual = ("synthetic_service_manual.pdf", "Before servicing the drive, disconnect main power and wait 90 seconds.")
scan = ("synthetic_scanned_retention.pdf", "Archived invoices are retained for seven years from closure.")

for name, expected in (("keyword-manual", manual), ("keyword-scan", scan), ("semantic-scan", scan)):
    result, = read(name)["results"]
    observed = result["source_uri"], result["text_content"].strip()
    assert observed == expected, (name, observed)
    print(f"{name}: {observed[0]} — {observed[1]}")
PY
RAGVAULT_PROOF
```

The default keyword queries exercise the product's ordinary search path. The semantic query explicitly uses vector-only PostgreSQL search with the minimum score set to zero. It checks the highest-ranked result for this two-document corpus.

## What the evaluation covers

In the independent v2.17.2 backend run that this guide adapts, the backend produced the listed passages and sources on both synthetic PDFs. The image-only PDF had no selectable text. With OCR disabled, the same scan stored only a metadata entry. The first upload included model download time. Docker image caches, networking and hardware affect runtime.

This evaluation starts the backend directly. Desktop setup, air-gapped provisioning, complex scanned layouts, handwriting, page-accurate citations and large-corpus performance require separate validation. RagVault returns passages. Any generated answer or data transfer by a connected AI client depends on that client.

[Community evaluation and commercial licensing](https://github.com/valginer0/PGVectorRAGIndexer/blob/7f86a23a7c9ef4439adaacbee7421cd2795e5621/COMMERCIAL.md) · [Self-Service pricing and terms](https://www.ragvault.net/#pricing)
