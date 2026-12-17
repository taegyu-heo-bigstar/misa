# Mermaid diagram assets

Authoritative sources: `sources/<document>/<number>.mmd`. Generated mobile-friendly PNGs: `images/<same path>/<number>.png`. Existing Markdown embeds relative PNG links and links to source files. Do not edit generated PNGs manually. GitHub Actions renders on relevant dev pushes or manual dispatch, validates links and commits only generated images. No AI or external rendering API. Mermaid CLI 11.12.0, Node 22, Korean Noto CJK fonts, white background, 2× scale. First render must finish before image links work.

Edit the .mmd source; new diagrams require a source and relative image/source links in the original Markdown. Remove the source and both links to delete a diagram; orphan PNGs are removed after a successful render. Do not use inline Mermaid fences. For local rendering install Node 22, Python 3.12, Git and fonts-noto-cjk, then run:

```sh
npm install --global @mermaid-js/mermaid-cli@11.12.0
python scripts/render-mermaid.py --check-links
python scripts/render-mermaid.py --jobs 2
```

[Workflow](../../.github/workflows/render-mermaid.yml) · [Mermaid CLI](https://github.com/mermaid-js/mermaid-cli).

## 문서별 원본 (28개)

| 문서 | 도식 수 |
|---|---:|
| [architecture/SDS.md](../architecture/SDS.md) | 1 |
| [design/ERD.md](../design/ERD.md) | 7 |
| [design/UID.md](../design/UID.md) | 1 |
| [design/class-diagram.md](../design/class-diagram.md) | 8 |
| [design/sequence-diagram.md](../design/sequence-diagram.md) | 11 |
