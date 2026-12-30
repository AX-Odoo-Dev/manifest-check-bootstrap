# AX-Odoo-Dev manifest-check bootstrap

One-command installer for the manifest-check workflow, script and config in any AX Odoo repo.

## Install into an existing cloned repo

```bash
cd <your-repo>
curl -fsSL https://raw.githubusercontent.com/AX-Odoo-Dev/manifest-check-bootstrap/main/setup.sh | bash -s -- --series 20.0
```

or with `wget`:

```bash
cd <your-repo>
wget -qO- https://raw.githubusercontent.com/AX-Odoo-Dev/manifest-check-bootstrap/main/setup.sh | bash -s -- --series 19.0
```

What it installs:
- `scripts/check_manifest.py`
- `.github/workflows/manifest-check.yml` (runs `python scripts/check_manifest.py`, **no `--all`**)
- `.manifest-check.json` with `odoo_series` set to your chosen series (other fields left empty so third-party modules keep their own author/website/license)
- Ensures `.gitignore` has `.DS_Store`, `__pycache__/`, `*.pyc`
- Runs `python3 scripts/check_manifest.py --all`

## Full flow: branch + push + PR to dev

```bash
curl -fsSL .../setup.sh | bash -s -- --series 20.0 --pr
```

Add `--merge` to automatically merge the PR once checks pass and it is `CLEAN`.

## Options

| Option | Description |
|---|---|
| `-s, --series SERIES` | Odoo series (`19.0`, `20.0`, ...). Default `20.0` (or `ODOO_SERIES` env var) |
| `-b, --base-url URL` | Override template source (for local testing / mirrors) |
| `--branch NAME` | Branch name for `--pr` (default `chore-manifest-check`) |
| `--pr` | Create branch, commit, push, open PR to `dev` (falls back to `main`) |
| `--merge` | With `--pr`, merge once checks pass and PR is `CLEAN` |
| `-h, --help` | Usage |

## Materials

- `templates/check_manifest.py` — shared check script
- `templates/manifest-check.yml` — CI workflow (no `--all`)
- `templates/manifest-check.json` — config template (`odoo_series` filled by `setup.sh`)
