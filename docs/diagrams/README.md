# Mermaid diagram assets

Markdown embeds mobile-friendly PNGs from `images/<document>/<number>.png` and links to their sources in `sources/<document>/<number>.mmd`. Render locally and commit the changed PNGs with their sources. Mermaid CLI uses a white background and 2× scale.

Edit the .mmd source; new diagrams require a source and relative image/source links in the original Markdown. Remove the source and both links to delete a diagram; orphan PNGs are removed after a successful render. Do not use inline Mermaid fences. For local rendering install Node 22, Python 3.12, Git and fonts-noto-cjk, then run:

```sh
npm install --global @mermaid-js/mermaid-cli@11.12.0
python scripts/render-mermaid.py --check-links
python scripts/render-mermaid.py --jobs 2
```

[Mermaid CLI](https://github.com/mermaid-js/mermaid-cli)

## 문서별 원본 (28개)

| 문서 | 도식 수 |
|---|---:|
| [architecture/SDS.md](../architecture/SDS.md) | 1 |
| [design/ERD.md](../design/ERD.md) | 7 |
| [design/UID.md](../design/UID.md) | 1 |
| [design/class-diagram.md](../design/class-diagram.md) | 8 |
| [design/sequence-diagram.md](../design/sequence-diagram.md) | 11 |
