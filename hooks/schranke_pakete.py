"""Polier gate "Pakete" (packages): asks before installing a package the project does not know yet.

Language models invent package names. Whoever registers such a name runs their own code on installation.
The check needs no network: a name is fine if it is in the project's manifest or lockfile or is one of the
widely used packages. Everything else needs a look before it runs.
Covered: npm, pnpm, yarn, bun, pip, uv, poetry, pipx.
"""

import json
import os
import re

from befehl import basis, ohne_runner, ohne_umleitungen, trockenlauf
from sprache import t as _t

NAME = "Pakete"
NAME_EN = "Packages"
URTEIL = "ask"
AUSWEG = _t(
    "Stimmt der Name, gibt der Nutzer den Befehl frei. Vorher zeigt 'npm view <name>' oder "
    "'pip index versions <name>', ob es das Paket gibt und von wem es ist.",
    "If the name is right, the user approves the command. Before that, 'npm view <name>' or "
    "'pip index versions <name>' shows whether the package exists and who publishes it.",
)

# program -> subcommands that add packages
NODE = {
    "npm": {"install", "i", "add"},
    "pnpm": {"add", "install", "i"},
    "yarn": {"add"},
    "bun": {"add", "install", "i"},
}
PYTHON = {"pip": {"install"}, "pipx": {"install"}, "poetry": {"add"}, "uv": {"add"}}
PIP = re.compile(r"pip(\d+(\.\d+)?)?")
# options whose next word is a value, not a package name
MIT_WERT = {
    "node": set("--prefix -w --workspace --registry --tag --cache --loglevel -C --dir --filter -F --cwd --otp".split()),
    "python": set(
        "-r --requirement -c --constraint -e --editable -t --target -i --index-url --extra-index-url -f --find-links "
        "--prefix --root --python -p --platform --python-version --implementation --abi --only-binary --no-binary "
        "--config-settings -C --upgrade-strategy --progress-bar --src --cert --client-cert --proxy --retries "
        "--timeout --cache-dir --log --trusted-host --report --group -G --extra --optional --extras -E --source "
        "--index --default-index --with --spec --pip-args --suffix --exists-action --constraints --overrides "
        "--package --directory --project".split()
    ),
}
KEIN_REGISTRY_NAME = ("git+", "file:", "link:", "workspace:", "github:", "jsr:")
# "alias@npm:package" and "npm:package" load the package after npm:, not the alias
NPM_ALIAS = re.compile(r"^(?:(?:@[^/@\s]+/)?[^@\s]+@)?npm:")
# What names in the registry look like. Anything that does not match cannot be a package there.
GUELTIG = {
    "node": re.compile(r"(@[a-z0-9~-][a-z0-9._~-]*/)?[a-z0-9~-][a-z0-9._~-]*"),
    "python": re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?"),
}
ARCHIVE = (".tgz", ".whl", ".tar.gz", ".zip")
PYTHON_DATEIEN = ("pyproject.toml", "setup.py", "setup.cfg", "Pipfile", "uv.lock", "poetry.lock", "environment.yml")
MAX_DATEI = 2 * 1024 * 1024

# Only the owner of a registered scope can publish under it: an invented name there fails
# instead of loading someone else's code.
SCOPES = tuple(
    "@types/ @babel/ @typescript-eslint/ @eslint/ @vitejs/ @vitest/ @testing-library/ @playwright/ @tanstack/ "
    "@radix-ui/ @tailwindcss/ @reduxjs/ @angular/ @vue/ @nuxt/ @sveltejs/ @astrojs/ @nestjs/ @prisma/ @supabase/ "
    "@aws-sdk/ @google-cloud/ @azure/ @anthropic-ai/ @modelcontextprotocol/ @cloudflare/ @vercel/ @next/ "
    "@react-native/ @expo/ @emotion/ @mui/ @headlessui/ @heroicons/ @hookform/ @stripe/ @sentry/ @storybook/ "
    "@swc/ @rollup/ @esbuild/ @trpc/ @octokit/ @capacitor/ @electron/ @tauri-apps/ @floating-ui/ @dnd-kit/ "
    "@react-three/ @fontsource/ @fontsource-variable/ @iconify/ @axe-core/ @openai/ @mdi/".split()
)
BEKANNT = {
    "node": frozenset(
        "react react-dom react-router react-router-dom next vue vue-router pinia nuxt svelte astro solid-js preact "
        "express fastify koa hono cors helmet morgan body-parser cookie-parser compression multer dotenv lodash "
        "underscore ramda axios node-fetch undici got ws socket.io socket.io-client typescript ts-node tsx tsup "
        "esbuild rollup vite vitest webpack webpack-cli parcel turbo eslint prettier jest ts-jest mocha chai sinon "
        "supertest playwright puppeteer cypress husky lint-staged nodemon concurrently cross-env rimraf glob "
        "fast-glob chokidar fs-extra minimist yargs commander chalk picocolors ora inquirer prompts debug uuid "
        "nanoid dayjs date-fns moment luxon zod yup joi ajv tailwindcss postcss autoprefixer sass less "
        "styled-components clsx classnames tailwind-merge class-variance-authority lucide-react framer-motion "
        "motion three d3 chart.js recharts zustand redux react-redux jotai immer swr react-hook-form formik i18next "
        "react-i18next prisma drizzle-orm drizzle-kit mongoose mongodb pg mysql2 sqlite3 better-sqlite3 redis "
        "ioredis knex sequelize typeorm jsonwebtoken bcrypt bcryptjs passport stripe openai sharp marked "
        "markdown-it cheerio jsdom electron electron-builder expo react-native wrangler vercel netlify-cli firebase "
        "firebase-tools npm pnpm yarn serve http-server semver yaml js-yaml pino winston ejs handlebars qs "
        "form-data mime lru-cache p-limit execa zx typedoc terser core-js tslib rxjs graphql msw happy-dom "
        "eslint-config-prettier eslint-plugin-react eslint-plugin-react-hooks eslint-plugin-import "
        "typescript-eslint globals sonner vaul cmdk gsap lenis playwright-core puppeteer-core electron-updater "
        "electron-vite acorn acorn-walk js-beautify nodemailer postgres simple-icons server-only".split()
    ),
    "python": frozenset(
        "pip setuptools wheel build twine virtualenv pipx uv poetry hatch hatchling flit pdm requests httpx urllib3 "
        "aiohttp certifi idna charset-normalizer numpy pandas scipy matplotlib seaborn plotly scikit-learn "
        "statsmodels sympy pillow opencv-python torch torchvision torchaudio tensorflow keras jax transformers "
        "faster-whisper "
        "datasets tokenizers huggingface-hub accelerate sentence-transformers openai anthropic tiktoken langchain "
        "pytest pytest-cov pytest-asyncio pytest-mock pytest-xdist coverage tox nox hypothesis ruff black isort "
        "flake8 pylint mypy pyright pre-commit bandit flask django fastapi starlette uvicorn gunicorn jinja2 "
        "werkzeug click typer rich tqdm colorama pydantic pydantic-settings attrs sqlalchemy alembic psycopg2 "
        "psycopg2-binary psycopg pymysql redis pymongo celery boto3 botocore pyyaml toml tomli python-dotenv "
        "python-dateutil pytz tzdata six packaging typing-extensions beautifulsoup4 lxml selenium playwright "
        "scrapy jupyter jupyterlab notebook ipython ipykernel streamlit gradio openpyxl xlrd python-docx pypdf "
        "reportlab markdown pygments cryptography pyjwt bcrypt passlib paramiko psutil watchdog orjson ujson "
        "websockets aiofiles anyio trio networkx numba polars pyarrow duckdb xgboost lightgbm nltk spacy mcp "
        "pyinstaller cython pyserial pygame mutagen librosa soundfile yt-dlp python-multipart email-validator "
        "itsdangerous markupsafe greenlet loguru structlog sentry-sdk httpcore h11 pywin32 pexpect tabulate pydub "
        "imageio scikit-image shapely geopandas mkdocs mkdocs-material sphinx docutils "
        "pymupdf onnx onnxruntime capstone pefile".split()
    ),
}


def _art(p, args):
    """(kind, words after the subcommand, global) for an install command, otherwise (None, [], False)."""
    weltweit = False
    if p == "uv" and args[:1] == ["pip"]:
        p, args = "pip", args[1:]
    elif p == "uv" and args[:1] == ["tool"]:
        p, args = "pipx", args[1:]
    elif p == "yarn" and args[:1] == ["global"]:
        args, weltweit = args[1:], True
    if PIP.fullmatch(p):
        p = "pip"
    art = "node" if p in NODE else "python" if p in PYTHON else None
    stelle = next((i for i, a in enumerate(args) if not a.startswith("-")), None)
    if not art or stelle is None or args[stelle].lower() not in {**NODE, **PYTHON}[p]:
        return None, [], False
    rest = args[:stelle] + args[stelle + 1 :]
    weltweit = weltweit or p == "pipx" or (art == "node" and bool({"-g", "--global"} & set(rest)))
    return art, rest, weltweit


def _angaben(args, art, p=""):
    """Everything after the subcommand that is neither a switch nor the value of a switch."""
    angaben, i, offen = [], 0, 0
    mit_wert = MIT_WERT[art] - ({"--optional"} if p == "poetry" else set())  # in poetry a switch without a value
    while i < len(args):
        if offen:  # words inside $( ... ) belong to another command
            offen += args[i].count("(") - args[i].count(")")
            i += 1
        elif args[i].startswith("-"):
            i += 2 if args[i] in mit_wert else 1
        elif args[i + 1 : i + 2] == ["@"]:  # "name @ address": the address decides what is loaded
            i += 3
        else:
            angaben.append(args[i])
            offen = max(0, args[i].count("(") - args[i].count(")")) if "$(" in args[i] else 0
            i += 1
    return angaben


def _aus_registry(angabe):
    """False for paths, archives, addresses and Git sources: no package name decides what is loaded there."""
    if angabe.startswith((".", "~", "/", *KEIN_REGISTRY_NAME)) or "://" in angabe or "\\" in angabe:
        return False
    if angabe.lower().endswith(ARCHIVE) or re.match(r"^[A-Za-z]:", angabe):
        return False
    return angabe.startswith("@") or "/" not in angabe


def _name(angabe, art):
    """Package name without version and extras, spelled the way the registry compares it."""
    if art == "node":
        treffer = re.match(r"^(@[^/@\s]+/[^@\s]+|[^@\s]+)", angabe)
        return treffer.group(1).lower() if treffer else ""
    return re.sub(r"[-_.]+", "-", re.split(r"[\[=<>!~;@\s]", angabe, maxsplit=1)[0]).lower()


def _aufwaerts(cwd):
    """The folders from cwd up to the repo root, at most six."""
    ordner = os.path.abspath(cwd)
    for _ in range(6):
        yield ordner
        eltern = os.path.dirname(ordner)
        if os.path.exists(os.path.join(ordner, ".git")) or eltern == ordner:
            return
        ordner = eltern


def _lies(pfad):
    try:
        if os.path.getsize(pfad) > MAX_DATEI:
            return ""
        with open(pfad, encoding="utf-8", errors="replace") as datei:
            return datei.read()
    except OSError:
        return ""


def _deklariert(cwd, art):
    """Names the project already lists: from package.json or from the Python manifests and lockfiles."""
    namen = set()
    for ordner in _aufwaerts(cwd):
        if art == "node":
            try:
                daten = json.loads(_lies(os.path.join(ordner, "package.json")) or "{}")
            except ValueError:
                continue
            for feld in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                if isinstance(daten, dict) and isinstance(daten.get(feld), dict):
                    namen |= {n.lower() for n in daten[feld]}
            continue
        try:
            dateien = [d for d in os.listdir(ordner) if d in PYTHON_DATEIEN or re.fullmatch(r"requirements.*\.txt", d)]
        except OSError:
            continue
        # shortcut: every word in these files counts as declared; parse more precisely if that causes wrong verdicts
        for datei in dateien:
            for wort in re.findall(r"[A-Za-z0-9][A-Za-z0-9._-]*", _lies(os.path.join(ordner, datei))):
                namen.add(_name(wort, "python"))
    return namen


def pruefe_teil(teil):
    w = ohne_runner(teil.woerter or [])
    if len(w) < 2:
        return None
    p = basis(w[0])
    art, args, weltweit = _art(p, ohne_umleitungen(w[1:]))
    if not art or trockenlauf(args):
        return None
    angaben = [NPM_ALIAS.sub("", a) if art == "node" else a for a in _angaben(args, art, p)]
    namen = list(dict.fromkeys(_name(a, art) for a in angaben if _aus_registry(a)))
    offen = next((n for n in namen if "$" in n or "`" in n), None)
    if offen:
        return _t(
            f"{p} installiert ein Paket, dessen Name erst beim Ausführen feststeht ({offen})",
            f"{p} installs a package whose name is only known at run time ({offen})",
        )
    fremd = [n for n in namen if GUELTIG[art].fullmatch(n) and n not in BEKANNT[art] and not n.startswith(SCOPES)]
    if not fremd:
        return None
    if not weltweit:
        deklariert = _deklariert(teil.cwd, art)
        fremd = [n for n in fremd if n not in deklariert]
    if not fremd:
        return None
    liste = ", ".join(fremd[:3]) + (
        _t(f" und {len(fremd) - 3} weitere", f" and {len(fremd) - 3} more") if fremd[3:] else ""
    )
    return _t(
        f"{p} installiert ein Paket, das das Projekt noch nicht führt und das nicht zu den verbreiteten gehört: "
        f"{liste}. Erfundene oder vertippte Namen sind ein Angriffsweg",
        f"{p} installs a package that the project does not use yet and that is not among the common ones: "
        f"{liste}. Invented or misspelled names are an attack path",
    )
