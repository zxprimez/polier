"""Polier gate "Migration": stops commands that empty or delete databases."""

import re

from befehl import basis, lies, ohne_runner, ohne_zeichenketten
from sprache import t as _t

NAME = "Migration"
NAME_EN = "Migration"
URTEIL = "deny"
AUSWEG = _t(
    "Eine neue Migration schreiben statt Daten zu löschen; Zurücksetzen nur nach Freigabe durch den Nutzer "
    "und nur auf einer lokalen Testdatenbank.",
    "Write a new migration instead of deleting data; reset only after the user has approved it "
    "and only on a local test database.",
)

# Subcommands of Laravel, Rails, Sequelize, TypeORM, Doctrine, Ecto, Redis and Liquibase
GEFAHR = {
    "migrate:fresh",
    "migrate:reset",
    "migrate:refresh",
    "db:wipe",
    "db:drop",
    "db:reset",
    "db:schema:load",
    "db:purge",
    "db:truncate_all",
    "db:migrate:reset",
    "db:migrate:undo:all",
    "db:seed:undo:all",
    "db:seed:replant",
    "schema:drop",
    "doctrine:schema:drop",
    "doctrine:database:drop",
    "ecto.drop",
    "ecto.reset",
    "dropall",
    "flushall",
    "flushdb",
}
TEXT = {"echo", "printf", "grep", "rg", "ag", "cat", "less", "more", "head", "tail", "sed", "awk", "git", "find", "ls"}
TEXT |= {"man", "which", "type", "code", "vim", "nano", "write-host", "write-output", "select-string", "get-content"}
DB_CLIENTS = {"psql", "pgcli", "mysql", "mycli", "mariadb", "sqlite3", "sqlite", "litecli", "sqlcmd", "duckdb"}
DB_CLIENTS |= {"clickhouse", "clickhouse-client", "mongosh", "mongo", "cockroach", "cqlsh", "snowsql", "bq", "usql"}
CODE_LOESCHT = _t("Code löscht die Datenbank", "code deletes the database")
AUSFUEHRUNG = re.compile(r"\.(?:execute\w*|query|exec|run|raw|prepare)\s*\(|\b(?:mysqli?_query|pg_query)\s*\(", re.I)
DATENBANK = re.compile(
    r"sqlite|psycopg|pymysql|mysql|mariadb|sqlalchemy|asyncpg|duckdb|postgres|knex|prisma|sequelize|mongo|redis"
    r"|createConnection|new (?:Pool|Client|Database|DatabaseSync)\(|\bconnect\s*\(|\bcursor\b",
    re.I,
)
SQL = [
    (
        re.compile(r"\bdrop\s+(?:table|database|schema|collection|keyspace)\b", re.I),
        _t("DROP löscht Tabellen oder Datenbanken", "DROP deletes tables or databases"),
    ),
    (
        re.compile(r"\btruncate\s+(?:table\s+)?[\w\"`\[]", re.I),
        _t("TRUNCATE leert eine Tabelle", "TRUNCATE empties a table"),
    ),
    (
        re.compile(r"\bdelete\s+from\s+[\w\"`.\[\]]+\s*(?:;|$|[\"')])", re.I | re.M),
        _t("DELETE ohne WHERE leert eine Tabelle", "DELETE without WHERE empties a table"),
    ),
    (
        re.compile(r"\.dropDatabase\s*\(|\bdrop_all\s*\(|\.dropCollection\s*\(|\bdb\.\w+\.drop\s*\(", re.I),
        CODE_LOESCHT,
    ),
]
DATEI_OPTIONEN = {"-f", "--file", "-i", "--input-file", "<"}


def _sql(text):
    for muster, grund in SQL:
        if muster.search(text):
            return grund
    return None


def _ist_client(w):
    p, al = basis(w[0]), [a.lower() for a in w[1:]]
    return (
        any(basis(a) in DB_CLIENTS for a in w)  # also docker exec db psql ...
        or (p == "prisma" and al[:2] == ["db", "execute"])
        or (p == "wrangler" and al[:2] == ["d1", "execute"])
        or (p == "turso" and al[:2] == ["db", "shell"])
        or (p in ("rails", "rake") and "dbconsole" in al)
    )


def pruefe_teil(teil):
    w = ohne_runner(teil.woerter or [])
    if not w:
        return None
    p, al = basis(w[0]), [a.lower() for a in w[1:]]
    if p in TEXT:
        return None
    gefahr = GEFAHR & set(al)
    if gefahr:
        return _t(
            f"{sorted(gefahr)[0]} löscht Daten in der Datenbank", f"{sorted(gefahr)[0]} deletes data in the database"
        )
    if p == "prisma" and (("migrate" in al and "reset" in al) or ({"--force-reset", "--accept-data-loss"} & set(al))):
        return _t(
            "prisma setzt die Datenbank zurück oder nimmt Datenverlust in Kauf",
            "prisma resets the database or accepts data loss",
        )
    if p == "supabase" and "db" in al and "reset" in al:
        return _t("supabase db reset löscht die Datenbank", "supabase db reset deletes the database")
    if p in ("diesel", "sqlx") and "database" in al and {"reset", "drop"} & set(al):
        return _t(f"{p} löscht die Datenbank", f"{p} deletes the database")
    if p == "dotnet" and {"ef", "database", "drop"} <= set(al):
        return _t("dotnet ef database drop löscht die Datenbank", "dotnet ef database drop deletes the database")
    if p == "drizzle-kit" and (al[:1] == ["drop"] or ("push" in al and "--force" in al)):
        return _t("drizzle-kit löscht Tabellen ohne Rückfrage", "drizzle-kit deletes tables without confirmation")
    if p in ("alembic", "flask") and "downgrade" in al and "base" in al:
        return _t("downgrade base entfernt alle Tabellen", "downgrade base removes all tables")
    if p == "knex" and "migrate:rollback" in al and "--all" in al:
        return _t(
            "knex migrate:rollback --all entfernt alle Tabellen", "knex migrate:rollback --all removes all tables"
        )
    if (p == "django-admin" or "manage.py" in [basis(a) for a in al]) and {"flush", "reset_db"} & set(al):
        return _t("Django flush leert die Datenbank", "Django flush empties the database")
    if p == "flyway" and "clean" in al or p == "atlas" and {"schema", "clean"} <= set(al):
        return _t(f"{p} clean löscht alle Objekte der Datenbank", f"{p} clean deletes all objects in the database")
    if "doctrine:fixtures:load" in al and "--append" not in al:
        return _t(
            "doctrine:fixtures:load leert vorher die Datenbank", "doctrine:fixtures:load empties the database first"
        )
    if p == "dropdb":
        return _t("dropdb löscht eine Datenbank", "dropdb deletes a database")
    if p in ("docker", "docker-compose", "podman") and (
        ("down" in al and {"-v", "--volumes"} & set(al))
        or ("system" in al and "prune" in al and "--volumes" in al)
        or any(al[i : i + 2] in (["volume", "rm"], ["volume", "remove"], ["volume", "prune"]) for i in range(len(al)))
    ):
        # Volumes are often the database, but not always: a human decides
        return (
            "ask",
            _t(
                f"{p} löscht Volumes, oft mit den Daten einer Datenbank",
                f"{p} deletes volumes, often holding a database's data",
            ),
        )
    return None


def pruefe_code(code):
    """SQL in embedded code counts only if the code sends it to a database. A human decides.

    Scripts that edit files often contain SQL only as text. So the call must be outside strings.
    """
    grund = _sql(code.text)
    kern = ohne_zeichenketten(code.text)
    if grund == CODE_LOESCHT:
        grund = _sql(kern)
    elif grund and not (AUSFUEHRUNG.search(kern) and DATENBANK.search(code.text)):
        grund = None
    return ("ask", f"{grund} ({code.herkunft})") if grund else None


def pruefe_alle(teile, kontext):
    """SQL passed to database clients: on the command line, in heredocs and in .sql files they read."""
    clients = [t for t in teile if t.woerter and _ist_client(ohne_runner(t.woerter) or ["-"])]
    if not clients:
        return None
    texte = [t.roh for t in teile] + [t.heredoc for t in teile]
    for t in teile:  # cat drop.sql | psql
        if t.prog in ("cat", "type", "get-content") and t.woerter:
            texte += [lies({"cwd": t.cwd}, a) or "" for a in t.woerter[1:] if not a.startswith("-")]
    for t in clients:
        w = t.woerter
        for i, a in enumerate(w[:-1]):
            if a.lower() in DATEI_OPTIONEN:
                texte.append(lies({"cwd": t.cwd}, w[i + 1]) or "")
        for a in w[1:]:  # psql <drop.sql, without a space
            umleitung = re.fullmatch(r"0?<([^<&(].*)", a)
            if umleitung:
                texte.append(lies({"cwd": t.cwd}, umleitung.group(1)) or "")
    return _sql("\n".join(texte))
