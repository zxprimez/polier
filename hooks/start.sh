#!/bin/sh
# Starts a Polier hook with a Python that really works: start.sh <hook> <seconds>
#
# On Windows python3 can be the placeholder of the Microsoft Store, or hang while the Store repairs Python. A hanging
# Python once blocked every command in six sessions for 45 minutes. So Python gets a time limit here. If it does not
# start, work goes on and the person is told; the command guard then only checks for a few dangerous words and asks.
hook=$1
sekunden=$2
ordner=${0%[/\\]*} # a Windows path can come with backslashes
gemerkt=${CLAUDE_PLUGIN_DATA:+$CLAUDE_PLUGIN_DATA/python}
eingabe=$(cat)

# full path: on Windows a different program is called timeout too. macOS has none, but no placeholder either
frist='/usr/bin/timeout -k 1'
[ -x /usr/bin/timeout ] || frist=

startet() {
    ${frist:+$frist 4} "$1" -c 'import sys; sys.exit(sys.version_info < (3, 9))' </dev/null >/dev/null 2>&1
}

suche() {
    haenger=0
    for name in python3 python python3.14 python3.13 python3.12 python3.11 python3.10 python3.9 py; do
        python=$(command -v "$name") || continue
        startet "$python"
        case $? in
            0)
                [ -n "$gemerkt" ] && mkdir -p "$CLAUDE_PLUGIN_DATA" && printf '%s\n' "$python" >"$gemerkt"
                return 0
                ;;
            124 | 137)
                haenger=$((haenger + 1))
                [ "$haenger" -ge 2 ] && break # the hook itself has a time limit too
                ;;
        esac
    done
    return 1
}

deutsch() { [ "$(printf %s "$POLIER_SPRACHE" | tr DE de)" = de ]; }

ohne_python() {
    # Remember the outage for two minutes, so that not every command waits for it
    if [ "$1" = neu ] && [ -n "$gemerkt" ]; then
        rm -f "$gemerkt"
        mkdir -p "$CLAUDE_PLUGIN_DATA" && : >"$gemerkt.aus"
    fi
    if [ "$hook" = bauaufsicht ] && [ "$POLIER_MODUS" != schatten ] && printf %s "$eingabe" | grep -qiE \
        'rm +(-[a-z-]+ +)*(-[a-z]*r|--recursive)|remove-item|rimraf|rmtree|(rmdir|rd) +/s|reset +--hard|git[^"|;&]* (clean|restore|filter-branch)|git[^"|;&]* checkout +(-f|--|\.)|push[^"|;&]* (-f|--force|--delete|\+)|branch +(-D|--delete)|stash +(clear|drop)|--no-verify|drop +(table|database|schema)|truncate +table|(migrate|db) +(reset|push|deploy)|terraform|kubectl|(npm|pnpm|yarn|cargo|twine) +(publish|upload)|mkfs|dd +if=|base64 +(-d|--decode)|(^|[^a-z])\.env'; then
        if deutsch; then
            grund='Polier konnte den Befehl nicht genau pr\u00fcfen, weil Python nicht startet oder zu lange braucht, und er enth\u00e4lt ein riskantes Wort. Sicherer Weg: den Nutzer fragen'
        else
            grund='Polier could not check this command properly because Python does not start or takes too long, and it contains a risky word. Safe alternative: ask the user'
        fi
        printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "%s"}}\n' "$grund"
    elif [ "$1" = langsam ]; then
        if deutsch; then
            text="Polier: Die Pr\\u00fcfung ($hook) hat zu lange gedauert und wurde \\u00fcbersprungen."
        else
            text="Polier: the check ($hook) took too long and was skipped."
        fi
        printf '{"systemMessage": "%s"}\n' "$text"
    elif [ "$1" = neu ] || [ "$hook" = sitzungsstart ]; then
        if deutsch; then
            text='Polier pausiert: Python startet nicht. Die Arbeit l\u00e4uft weiter, nur offensichtlich riskante Befehle fragen noch nach. Pr\u00fcf in einem Terminal: python3 --version'
        else
            text='Polier is paused: Python does not start. Work goes on, only obviously risky commands still ask. Check in a terminal: python3 --version'
        fi
        printf '{"systemMessage": "%s"}\n' "$text"
    fi
    exit 0
}

[ -n "$gemerkt" ] && [ -e "$gemerkt.aus" ] && [ -n "$(find "$gemerkt.aus" -mmin -2)" ] && ohne_python bekannt

python=
[ -n "$gemerkt" ] && [ -r "$gemerkt" ] && read -r python <"$gemerkt"
# The acceptance check may take minutes: a hang there would only show at its limit, so test the start first
[ -n "$python" ] && [ "$hook" = abnahme_stop ] && { startet "$python" || python=; }
[ -n "$python" ] || suche || ohne_python neu

for versuch in 1 2; do
    # The hooks print once at the very end, so an aborted one has not printed anything yet
    printf %s "$eingabe" | ${frist:+$frist "$sekunden"} "$python" "$ordner/$hook.py"
    code=$?
    case $code in
        124 | 137) # one slow check is not an outage: only if Python does not start does Polier pause
            startet "$python" && ohne_python langsam
            ohne_python neu
            ;;
        49 | 126 | 127) # the remembered Python is gone or has become a placeholder
            [ "$versuch" = 1 ] && suche || ohne_python neu
            ;;
        *) break ;;
    esac
done
[ -n "$gemerkt" ] && [ -e "$gemerkt.aus" ] && rm -f "$gemerkt.aus"
exit "$code"
