# FACET-HOMEPAGE

Source of the FACET project homepage: a single static page (`homepage/`, no build step) and the scripts that generate its figures and clips (`tools/`). [`homepage/README.md`](homepage/README.md) describes the page and every script.

- Page: https://sage-physicalai.github.io/FACET-HOMEPAGE/
- Code: https://github.com/Sage-PhysicalAI/FACET
- Data: https://huggingface.co/datasets/Sage-PhysicalAI/FACET

## Publish

`.github/workflows/pages.yml` publishes `homepage/` to GitHub Pages on every push to `main`; a commit on `main` is live a minute or two later.

## Preview locally

```bash
cd homepage
python -m http.server 8000
# open http://127.0.0.1:8000/
```
