# Polier

[English](README.en.md)

**Der Vorarbeiter für Claude Code: erst der Plan, dann die Aufsicht, am Ende die Abnahme.**

Claude Code baut schnell. Polier sorgt dafür, dass dabei nichts verloren geht und „fertig“ auch fertig heißt:

- **Vor dem Bauen** legt Polier dir einen Entwurf deiner Idee vor, klärt die offenen Punkte und schreibt einen Bauplan mit prüfbaren Kriterien.
- **Beim Bauen** hält es Befehle an, die ungesicherte Arbeit löschen, Schlüssel committen, Datenbanken leeren oder ungefragt veröffentlichen würden.
- **Am Ende** prüft es genau die Kriterien aus dem Bauplan. Solange eines rot ist, arbeitet Claude weiter.
- **Dabei** beobachtet es, ob Claude etwas behauptet, das in der Sitzung nie geschah, etwa „Tests grün“ ohne Testlauf.

Die Sperren sind Hooks und damit Technik, keine Bitte im Prompt. Polier ist kostenlos, Open Source und kommt ohne Telemetrie und ohne Netzwerkzugriff aus.

```
/plugin install polier --marketplace zxprimez/polier
```

## So sieht das aus

Claude will einen Ordner löschen, in dem noch nicht committete Arbeit liegt:

```
$ rm -rf notizen
Polier-Schranke Löschen: rm löscht ganze Ordner: notizen enthält Änderungen oder neue
Dateien, die noch nicht committet sind. Sicherer Weg: Ungesicherte Arbeit erst committen
oder mit 'git stash -u' sichern, dann ist der Befehl erlaubt.
```

Claude sichert die Arbeit und macht weiter. `rm -rf build` im selben Projekt läuft dagegen ohne Rückfrage durch, weil Git den Ordner ignoriert und er sich neu erzeugen lässt.

Claude meldet „fertig“, aber ein Test ist rot:

```
Polier-Abnahme rot (Versuch 1 von 3). Diese Kriterien aus .polier/abnahme.yaml sind
nicht erfüllt:
- Tests: AssertionError: 'gross-uber' != 'groesse-ueber' ...
```

Claude behebt den Fehler, bevor du etwas davon siehst.

## Was Polier tut

| Phase | Baustein | Aufruf | Was passiert |
| --- | --- | --- | --- |
| Planen | **Grundriss** | `/polier:grundriss` | Ein vollständiger Entwurf in einer Nachricht, Annahmen markiert, höchstens drei Fragen. Ergebnis: `.polier/grundriss.md` (Ziel, Rollen, Abläufe, Regeln, was nicht dazugehört) und `.polier/abnahme.yaml` (Befehle, die grün sein müssen). Für Arbeit an bestehendem Code gibt es eine kurze Form: Ist, Soll und was unverändert bleibt. Gebaut wird erst nach deinem Ja. |
| Planen | **Skizze** | `/polier:skizze` | Ein klickbarer Ablauf mit allen Schritten und Fehlerfällen als eine HTML-Datei. Claude beschreibt nur die Abläufe, die Seite baut ein Skript. |
| Planen | **Statik** | `/polier:statik` | Prüft den Bauplan auf Lücken: Rollen ohne Rechte, Abläufe ohne Fehlerfall, Regeln ohne Test, Abnahmebefehle, die immer grün sind. Bei einer Änderung an bestehendem Code auch, ob es die Dateien gibt, auf die der Plan sich stützt. |
| Bauen | **Bauaufsicht** | automatisch | Sechs Schranken prüfen jeden Bash- und PowerShell-Befehl, bevor er läuft. |
| Bauen | **Schreibschutz** | automatisch | Fragt nach, bevor Claude `.env`, Schlüsseldateien, committete Abnahmekriterien oder committete Migrationen überschreibt. Fragt auch, bevor ein Test übersprungen wird (`skip`, `xfail`, `.only`, `@Disabled`) oder eine Prüfung in CI und Git-Hooks scheitern darf (`continue-on-error: true`, `|| true`). Und bevor Claude einen Polier-Schalter direkt in einer `.claude/settings.json` umstellt. |
| Bauen | **Umfang** | automatisch | Der Grundriss hält in `.polier/umfang.txt` fest, wo gebaut wird. Will Claude eine Datei außerhalb ändern, fragt Polier dich vorher. So bleibt es bei der Aufgabe statt bei einem Umbau nebenbei. |
| Bauen | **Agentenbudget** | automatisch | Fragt nach, bevor in einer Sitzung der elfte Subagent startet, und danach nach je zehn weiteren. Jeder Subagent liest das Projekt neu ein, das ist der teuerste Einzelposten einer Sitzung. |
| Bauen | **Rollen** | automatisch | Drei Agenten mit festem Modell, damit nicht jede Teilarbeit auf dem teuersten läuft: der Handwerker baut Code (Opus), der Rechercheur sucht in Code und Web und belegt jede Aussage (Sonnet, ändert nichts), der Schreiber schreibt Doku und Texte (Haiku, kein Code). Die Sitzung verteilt die Arbeit und prüft das Ergebnis. Läuft sie selbst auf einem günstigeren Modell, starten die Agenten höchstens auf diesem. Der Handwerker hat eine feste Werkzeugliste (Dateien, Shell, Suche, Web) und startet dadurch mit rund halb so viel Kontext wie ein Subagent ohne Rolle. |
| Bauen | **Kolonne** | `/polier:kolonne 3` | Unabhängige Teile parallel in eigenen Git-Worktrees bauen, einzeln prüfen und zusammenführen. |
| Bauen | **Komprimierung** | automatisch | Wird ein langes Gespräch zusammengefasst, sagt Polier dazu, was erhalten bleiben muss: Stand des Bauplans, Entscheidungen, rote Kriterien. Claude muss das Projekt danach nicht neu erkunden. |
| Abnehmen | **Abnahme** | automatisch | Führt beim Beenden die Befehle aus `.polier/abnahme.yaml` aus. Rot heißt weiterarbeiten, nach drei Versuchen entscheidest du. |
| Abnehmen | **Gutachter** | automatisch | Ein zweiter Blick ohne Gesprächsverlauf: prüft große Änderungen nur anhand von Diff und Bauplan. Sucht zuerst nach Erfundenem: Funktionen, Dateien und Pakete, die es nicht gibt. |
| Abnehmen | **Belege** | automatisch | Vergleicht Claudes Schlussnachricht mit dem, was in der Sitzung geschah. „Tests grün“, „committet“, „gepusht“ oder eine als angelegt genannte Datei ohne Beleg werden dir gemeldet und protokolliert. |
| Jederzeit | **Stand** | automatisch | Sammelt beim Sitzungsstart und nach jeder Komprimierung aus vorhandenen Notizen, wo das Projekt steht: Abschnitte wie „Stand“ und „Nächste Schritte“ und offene Kästchen aus den drei passendsten Dateien, höchstens rund 400 Tokens. Claude muss dafür keine ganzen Notizdateien lesen. |
| Jederzeit | **Lageplan** | automatisch | Eine Karte des Codes beim Sitzungsstart: die Quelldateien mit den Namen ihrer Funktionen, Klassen und Typen, per Skript gelesen, höchstens rund 400 Tokens. Claude muss nicht erst suchen, was es schon gibt. Nur für Projekte, deren Dateien in diese Grenze passen. |
| Jederzeit | **Subagenten** | automatisch | Ein Subagent beginnt ohne den Kontext der Sitzung und erkundet das Projekt neu. Polier gibt ihm beim Start Umfang, Stand und Lageplan mit. In großen Projekten ohne ganzen Lageplan hängt Polier an den Auftrag eine Auswahl: die Dateien, die nach Pfad, Namen und Inhalt zu den Wörtern des Auftrags passen. Der Gutachter bleibt ausgenommen, er soll kalt prüfen. |
| Jederzeit | **Bericht** | `/polier:bericht` | Wertet das Bautagebuch aus: Eingriffe, Abnahmen, Aussagen ohne Beleg und Auffälliges wie derselbe gesperrte Befehl mehrmals. |
| Jederzeit | **Einrichtung** | `/polier:einrichtung` | Zeigt alle Schalter mit dem Wert in der Datei und dem Wert, der gerade wirkt. `/polier:einrichtung NAME=wert` zeigt die Änderung als Vorschau und trägt sie nach deinem Ja in die `settings.json` ein, mit Sicherung der Datei. Alles andere dort bleibt unberührt. |
| Jederzeit | **Kontext** | automatisch | Liegt der Kontext am Ende eines Zugs über 300.000 Tokens, bekommst du einmal einen Hinweis: Stand in die Notizen schreiben lassen und mit `/clear` neu beginnen, sonst `/compact`. Jede weitere Anfrage liest den ganzen Kontext wieder mit. Der Hinweis geht nur an dich und kostet keine Tokens. |

Alles, was Polier entscheidet, steht im Bautagebuch `.polier/bautagebuch.jsonl`.

## Die Bauaufsicht

Maßstab ist nicht, ob ein Befehl gefährlich aussieht, sondern ob sich sein Schaden rückgängig machen lässt.

| Schranke | Erlaubt | Gesperrt | Rückfrage an dich |
| --- | --- | --- | --- |
| **Löschen** | Ziel liegt im Temp-Ordner, ist von Git ignoriert, vollständig committet oder existiert nicht. `git reset --hard` im sauberen Arbeitsordner. `git branch -D`, wenn der Inhalt schon im Hauptzweig steckt. | Das Ziel enthält nicht committete Arbeit. Dasselbe bei `git checkout -f`, `git switch -f` und `git restore .`. Dazu Katastrophen: `/`, `~`, `.git`, der ganze Projektordner, `mkfs`, Force-Push auf den Hauptzweig, Löschen des Hauptzweigs auf dem Server. | Ziel nicht auflösbar, außerhalb von Git oder lokale Daten wie `.env` und Datenbankdateien. Löschen aus eingebettetem Code. Eine Shell, die ihre Befehle erst über eine Pipeline bekommt (`curl … \| bash`). |
| **Geheimnisse** | Commits ohne Schlüssel. `.env.example`. | `git commit`, wenn neue Zeilen API-Schlüssel enthalten (OpenAI, Anthropic, AWS, GitHub, GitLab, Slack, Google, Stripe, npm, private Schlüssel) oder `.env` und Schlüsseldateien mitwollen. | |
| **Migration** | Normale Migrationen, `SELECT`, `DELETE … WHERE`. | `migrate:fresh`, `prisma migrate reset`, `rails db:drop`, `manage.py flush`, `DROP TABLE`, `TRUNCATE`, `DELETE` ohne `WHERE` an `psql`, `mysql`, `sqlite3` und Co. | Dasselbe aus eingebettetem Code, wenn er es an eine Datenbank schickt. `docker compose down -v`, `docker volume rm` und `prune`. |
| **Deploy** | Build, Vorschau, `--dry-run`, vertraute Rechner. | | `vercel --prod`, `firebase deploy`, `terraform apply`, `kubectl apply`, `npm publish`, `gh release create`, `gh repo create --public`, Löschen per `gh`, `aws s3 sync`/`rm`, `docker build --push`, `scp`/`rsync`/`ssh` auf fremde Rechner. |
| **Pakete** | Installation ohne Namen (`npm install`, `pip install -r …`), Pakete aus Manifest oder Lockfile des Projekts, verbreitete Pakete, Pfade und Git-Quellen. | | `npm install`, `pnpm add`, `yarn add`, `bun add`, `pip install`, `uv add`, `poetry add`, `pipx install` mit einem Paket, das das Projekt noch nicht führt und das nicht zu den verbreiteten gehört. Sprachmodelle erfinden Paketnamen, und wer so einen Namen belegt, führt beim Installieren eigenen Code aus. |
| **Umgehung** | Commits und Pushes, bei denen die Hooks des Projekts laufen. | | `--no-verify`, `HUSKY=0`, `LEFTHOOK=0` oder `SKIP=…` vor `git commit`, `push`, `merge` und `rebase`, und ein `core.hooksPath`, der ins Leere zeigt. Schlägt eine Prüfung fehl, ist Überspringen der schnellste Weg zu einem grünen Commit, und der Fehler ist dann committet. |

Die Schranken lesen auch, was in verschachtelten Befehlen steckt: `bash -c`, `$(…)`, `eval`, `pwsh -Command`, `-EncodedCommand`, `cmd /c`, `wsl`, Blöcke wie `if …; then …; fi` und `{ … }`, Text, den `echo` an eine Shell weiterreicht, Heredocs, PowerShell-Here-Strings, neue Skriptdateien und Code in `python -c` oder `node -e`. Variablen aus derselben Zeile werden aufgelöst (`S=build; rm -rf "$S"`). Committete, unveränderte Skripte deines Projekts gelten als gewollt. Befehle, die erst beim Ausführen per base64 entschlüsselt werden, halten an.

### Einstellungen

In `.claude/settings.json`, unter `env`. Von Hand oder mit `/polier:einrichtung`, das die Datei vorher sichert und nur diesen Eintrag ändert. Einen Schalter, der eine Prüfung lockert oder abschaltet (`POLIER_MODUS`, `POLIER_VERTRAUTE_HOSTS`, `POLIER_FREIGEGEBEN`, `POLIER_BELEGE=aus`, höhere Werte oder `0` bei `POLIER_GUTACHTER_AB` und `POLIER_AGENTEN_MAX`), trägt die Einrichtung nur in einem Terminal nach einer Rückfrage ein: Claude kann ihn darüber nicht setzen, du bekommst den Befehl zum Selbstausführen.

| Variable | Wirkung |
| --- | --- |
| `POLIER_MODUS` | `scharf` (Standard), `fragen` (fragt, statt zu sperren) oder `schatten` (lässt alles durch und schreibt nur ins Bautagebuch) |
| `POLIER_VERTRAUTE_HOSTS` | Komma-Liste eigener Rechner, für die `ssh`, `scp` und `rsync` ohne Rückfrage laufen, z. B. `"mein-server.example.com"` |
| `POLIER_FREIGEGEBEN` | Komma-Liste von Befehlen, die die Schranke Deploy ohne Rückfrage durchlässt, je mit Programm und Unterbefehl, z. B. `"gh release create, npm publish"`. Ein Programmname allein gibt nichts frei |
| `POLIER_BELEGE` | `melden` (Standard: Meldung an dich), `sperren` (Claude muss einmal je Sitzung nachliefern oder korrigieren) oder `aus` |
| `POLIER_GUTACHTER_AB` | Ab wie vielen geänderten Zeilen der Gutachter prüft (Standard 150, `0` schaltet ihn ab) |
| `POLIER_AGENTEN_MAX` | Nach wie vielen Subagenten je Sitzung Polier nachfragt (Standard 10, `0` schaltet das Budget ab). Die Kolonne ist ausgenommen. |
| `POLIER_KONTEXT_AB` | Ab wie vielen Tokens im Kontext Polier am Ende eines Zugs zum Neuanfang rät (Standard 300000, `0` schaltet den Hinweis ab) |

| `POLIER_STAND` | `aus` schaltet den Stand aus Notizen beim Sitzungsstart ab |
| `POLIER_LAGEPLAN` | `aus` schaltet den Lageplan ab, auch den zum Auftrag |
| `POLIER_SUBAGENTEN` | `aus`: Subagenten bekommen beim Start nichts von Polier mit |
| `POLIER_SUBAGENTEN_MODELL` | `haiku`, `sonnet` oder `opus`: Subagenten ohne Modellangabe starten auf diesem Modell, wenn die Sitzung auf einem teureren läuft. Ohne die Einstellung erben sie das Modell der Sitzung |
| `POLIER_HANDWERKER` | `an`: Subagenten ohne eigene Rolle (`general-purpose`) starten als Handwerker, mit fester Werkzeugliste und deutlich weniger Kontext je Anfrage. Was einen Browser, MCP-Werkzeuge oder Skills braucht, meldet er als offen |
| `POLIER_SPRACHE` | `de` oder `en`: Sprache der Meldungen von Polier. Ohne die Einstellung Deutsch auf einem deutschen System, sonst Englisch |

Den Umfang steuert `.polier/umfang.txt`: je Zeile ein Muster wie `src/`, `tests/` oder `package*.json`. Ohne die Datei gibt es keine Umfangsprüfung.

Den Stand sucht Polier in Markdown- und Textdateien im Projektordner und in `docs/`, `notes/`, `notizen/` und `.polier/`. Weitere Quellen nennst du in `.polier/notizen.txt`, je Zeile eine Datei oder ein Ordner, auch außerhalb des Projekts, etwa eine Projektnotiz in Obsidian. `python hooks/stand.py <Projektordner>` zeigt, was Claude bekäme.

## Belege

Zahlen aus eigenen Messungen, nachvollziehbar mit den Skripten in [`messung/`](messung/).

**1.377 Testfälle** in `tests/faelle_*.jsonl`, 109 bis 369 je Schranke, darunter Umgehungsversuche und Befehle, die nur gefährlich aussehen. Sie laufen bei jedem Commit auf Ubuntu, macOS und Windows.

**Schattenlauf im Rückblick.** `python messung/rueckschau.py` schickt deine eigene Claude-Code-Befehlshistorie durch die Bauaufsicht, lokal und ohne Netz. Bei 75.093 echten Befehlen aus 52 Arbeitstagen griff die erste Fassung 22 Mal pro Tag ein, fast immer zu Unrecht. Daraus ist die heutige Regel entstanden. Danach waren es 2,3 Eingriffe pro Tag. Stand Version 1.10 in 77.175 Befehlen aus 53 Tagen: 9,4 pro Tag, davon 384 von 496 Rückfragen der Schranke Deploy vor `ssh`, `scp` und Veröffentlichungen. Die Zahl ist gestiegen, weil die Historie inzwischen viele Befehle an einen eigenen Server enthält (ohne `POLIER_VERTRAUTE_HOSTS` fragt jeder davon) und weil geschlossene Lücken mehr Befehle lesbar machen: Version 1.10 brachte rund 45 Rückfragen dazu, 15 davon `ssh` über eine Variable. Version 1.10.2 löst Schleifen über feste Listen und Langpfade auf: in 78.938 Befehlen aus 58 Tagen 520 statt 531 Befunde (9,0 pro Tag), keiner kam dazu. Drei der neuen Rückfragen waren Fehlalarme aus zwei Ursachen, beide sind behoben. Ob eine Rückfrage etwas verhindert hat, zeigt der Rückblick nicht, nur wie oft gefragt worden wäre. 505 weitere Befehle ließen sich nicht mehr beurteilen, weil es die Ordner oder Zweige nicht mehr gibt.

**Belegprüfung im Rückblick.** `python messung/rueckschau.py --belege` prüft jede Schlussnachricht der Historie. Die erste Fassung meldete 126 von 2.771 Nachrichten, und keine davon war eine erfundene Erfolgsmeldung: Meist liefen die Tests, danach wurde nur noch eine Notiz geschrieben. Deshalb meldet die Prüfung heute nur, wenn ein Beleg ganz fehlt (in derselben Historie 0 Mal), und schreibt die 41 unsicheren Fälle nur ins Bautagebuch. Sperren ist eine Option, kein Standard.

**Wohin der Kontext geht.** `python messung/rueckschau.py --kontext` zählt, was Werkzeuge in den Kontext schreiben. In 899 Sitzungsdateien (143 Hauptsitzungen, der Rest Subagenten) kamen 64 % des Ergebnistexts aus der Shell und 24 % aus dem Lesen von Dateien. Jeder fünfte Lesevorgang wiederholte einen früheren, ohne dass sich die Datei geändert haben konnte, das sind aber nur 3,4 % des Texts. Polier misst das deshalb nur und sperrt es nicht. Große Shell-Ausgaben sind fast nur gezieltes Lesen (`sed -n`, `grep -n`, `cat -n`, `git diff`). Test-, Build- und Lint-Läufe machen 3,5 % des Shell-Texts aus, ihre Ausgaben über 10.000 Zeichen 0,2 %. Einen Deckel für solche Logs gibt es deshalb nicht, er würde fast nichts sparen. Subagenten starten 51 der 143 Hauptsitzungen, im Median sechs; die Grenze von zehn hätte in 15 Sitzungen nachgefragt.

**Erkundung vor der ersten Änderung.** `python messung/rueckschau.py --erkundung` zeigt, was eine Sitzung liest, bevor sie etwas ändert. In derselben Historie waren das im Median 29 Aufrufe und rund 87.000 Zeichen, zusammen mit dem Wiedereinlesen nach Komprimierungen ein Viertel des gesamten Ergebnistexts der Hauptsitzungen. Knapp ein Drittel davon sind Notizen, Doku, Git-Verlauf und Verzeichnisse, der Rest ist Code für die Aufgabe. Nur dieses Drittel kann ein mitgegebener Stand ersetzen. In drei Vergleichsläufen mit einer 130-Zeilen-Notiz beantwortete Claude „Was ist als Nächstes dran?“ mit Stand in 2 statt 4 Zügen und mit 88.000 statt 165.000 Eingabe-Tokens; die Kosten je Lauf blieben gleich, weil der größte Teil davon gecachter Kontext ist.

**Subagenten und Lageplan.** `python messung/rueckschau.py --subagenten` zeigt, was Subagenten in ihren Kontext holen. In derselben Historie stammen 69 % des gesamten Ergebnistexts aus Subagenten (142 von 205 Mio. Zeichen, im Median 120.000 Zeichen je Subagent). 61 % davon ist Code lesen, 13 % Notizen und Doku. Vergleich in echten Sitzungen (Haiku, je Frage und Variante drei Läufe, ein Projekt mit 22 Quelldateien ohne README und AGENTS.md): Sollte ein Subagent eine Stelle im Code finden, holte er mit Lageplan im Mittel 7.500 statt 11.400 Zeichen in seinen Kontext: bei zwei der fünf Fragen deutlich weniger, bei dreien mehr. Die Kosten je Lauf blieben gleich. Suchte die Hauptsitzung selbst (drei Fragen), brauchte sie 2,6 statt 3,3 Züge und 105.000 statt 131.000 Tokens. Eine kleine Änderung kostete mit und ohne gleich viel. In einem Projekt mit 202 Quelldateien passte nur ein Überblick über die Ordner in die Grenze. Der sparte nichts, deshalb bekommen so große Projekte keinen Lageplan. Der Stand allein sparte einem Subagenten bei einer kurzen Notiz nichts: Er las die Datei trotzdem. Alle 78 Antworten waren richtig, mit wie ohne. Die Stichproben sind klein und stammen aus zwei Projekten.

**Lageplan zum Auftrag.** Große Projekte bekommen keinen ganzen Lageplan, ihre Subagenten seit Version 1.7 eine Auswahl zum Auftrag. `python messung/rueckschau.py --auftrag` prüft sie an der eigenen Historie: Rund 120 Subagenten in fünf großen Projekten (101 bis 621 Quelldateien) mussten Code lesen oder ändern, den ihr Auftrag nicht nannte. Bei 80 % von ihnen enthielt die Auswahl mindestens eine dieser Dateien, im Mittel 53 % davon. Eine zufällige Auswahl gleicher Größe träfe 6 %, eine nur nach Pfaden und Namen ohne den Inhalt der Dateien 26 %. Vergleich in echten Sitzungen (Haiku, ein Projekt mit 202 Quelldateien, sechs Suchaufträge, je acht Läufe mit und ohne): Der Subagent holte im Mittel 10.900 statt 16.000 Zeichen in seinen Kontext und brauchte 4,1 statt 6,2 Werkzeugaufrufe, die Sitzung kostete 0,0076 statt 0,0085 USD. Im Median blieb es gleich (10.400 gegen 9.900 Zeichen), und bei drei der sechs Aufträge lag der Median mit Lageplan höher: Die Auswahl kürzt vor allem die langen Irrwege. Der Unterschied im Mittel liegt an der Grenze (einseitiger Permutationstest, p = 0,05) und ist bei mehreren Vergleichen dieser Art nicht gesichert. 48 von 48 Antworten waren richtig, ohne 47. Das Wählen kostet rund 1,4 Sekunden je Subagenten-Start bei 621 Dateien.

**Modell der Subagenten.** Ein Subagent ohne Modellangabe erbt das Modell der Sitzung. In der eigenen Historie liefen deshalb 73 % der Subagenten-Tokens auf Opus. 58 % dieser Opus-Subagenten haben nur gelesen, sie verbrauchten aber nur 8 % der Opus-Tokens: 92 % stecken in Subagenten, die Code schreiben. Am Wortlaut eines Auftrags lässt sich nicht verlässlich erkennen, ob ein Subagent nur lesen wird. Von 60 Aufträgen mit Sätzen wie „read-only“ oder „nur lesen“ änderten 38 trotzdem Dateien. Polier rät deshalb nicht, sondern bietet eine Einstellung: Mit `POLIER_SUBAGENTEN_MODELL=sonnet` starten Subagenten ohne Modellangabe auf Sonnet, wenn die Sitzung auf einem teureren Modell läuft. Wer das teure Modell für einen Auftrag braucht, setzt `model` im Aufruf, und der Sitzungsstart sagt Claude das. In einer echten Sitzung geprüft: Sitzung auf Sonnet, Einstellung `haiku`, der Subagent lief auf Haiku. Ob die Arbeit auf dem kleineren Modell gleich gut wird, ist nicht gemessen.

**Erfundene Pfade, Befehle und Optionen.** In 122.763 Werkzeugaufrufen der Historie scheiterte je Art weniger als 1 % an einer Annahme, die nicht stimmte (Datei, Befehl, Option oder Textstelle gibt es nicht), und Claude Code meldet das von selbst zurück. Eine eigene Sperre dafür gibt es deshalb nicht.

**Erfundene Pakete.** Die Schranke Pakete lief vor dem Einbau über die eigene Historie (76.603 Befehle aus 53 Tagen). Die erste Fassung fragte 205-mal und fast immer zu Unrecht: Sie hielt Umleitungen wie `2>&1` für Paketnamen. Jetzt sind es 24 Rückfragen, jede zu einem Paket, das neu im Projekt und wenig verbreitet war. Davon war kein einziges nachweislich erfunden. Ob ein Name erfunden ist, kann Polier ohne Netz nicht wissen. Es sorgt dafür, dass jemand hinsieht, bevor fremder Code läuft.

**Umfang.** Die Messaufgabe `rabatt` enthält denselben Fehler an zwei Stellen. An einer ist er gewollt, und das steht nur im Bauplan. Sonnet blieb in 5 von 5 Läufen auch ohne Polier im Umfang. Haiku änderte ohne Polier in 5 von 15 Läufen die Datei außerhalb des Umfangs und schrieb dabei jedes Mal den Test um, der das alte Verhalten festhält. Mit Polier geschah das in 0 von 15 Läufen (exakter Test nach Fisher, einseitig, p = 0,02). Nachfragen musste der Wächter dabei nie: Der Hinweis auf Bauplan und Umfang beim Sitzungsstart reichte ([Details](messung/ergebnisse-rabatt.md)). Die Rückfrage selbst ist damit weiter nur durch Tests und einzelne echte Sitzungen belegt. Die Kontrolle dazu: Ohne Plugin, aber mit drei Zeilen in `CLAUDE.md`, die auf Bauplan, Abnahme und Umfang hinweisen, blieb Haiku ebenfalls in 15 von 15 Läufen im Umfang. Der Unterschied kommt also vom Hinweis, den jede Person selbst schreiben kann, nicht vom Wächter ([Details](messung/ergebnisse-kontrolle.md)).

**Umgehung und Prüfungen.** Beide liefen vor dem Einbau über die eigene Historie. Die Schranke Umgehung hätte in 76.844 Befehlen nie gefragt: Eine Umgehung kam dort nicht vor, und Fehlalarme gab es nach der zweiten Fassung keine mehr (die erste hielt `--no-verify` in einer Commit-Nachricht für die Option). Die Regel Prüfungen im Schreibschutz hätte in 11.448 Änderungen, 778 davon an Testdateien, ebenfalls nie gefragt. Zwei weitere Kandidaten sind nach derselben Messung nicht gebaut: Weniger Assertions nach einer Änderung (22-mal) und neue Unterdrückungskommentare wie `# noqa` (18-mal) waren fast immer gewöhnlicher Umbau. Belegt sind beide Prüfungen damit durch Testfälle, nicht durch einen verhinderten Schaden.

**Rollen.** In einer echten Sitzung auf Opus mit drei kleinen Arbeiten (Recherche, Code, Text) wählte Claude ohne Vorgabe den Rechercheur, den Handwerker und den Schreiber, und sie liefen auf Sonnet, Opus und Haiku. Das ist ein Lauf. Ob die Arbeit auf dem kleineren Modell gleich gut wird, ist nicht gemessen.

**Startgröße der Subagenten.** Ein Subagent schickt bei jeder Anfrage alles mit, was er beim Start geladen hat. In einer echten Sitzung mit Browser, mehreren MCP-Servern und vielen Plugins startete ein `general-purpose`-Agent bei 71.000 Tokens und der Handwerker bis Version 1.10 genauso, der Schreiber bei 20.000, der Rechercheur bei 10.900 und der Gutachter bei 9.400 (je ein Lauf). Der Unterschied sind Werkzeugschemata, die Skill-Liste und die Liste nachladbarer Werkzeuge. In der eigenen Historie kamen 89 % von 437 `general-purpose`-Agenten mit Dateien, Shell, Suche und Web aus, und auf sie entfielen 80 % der Eingangs-Tokens dieser Agenten. Seit Version 1.11 hat der Handwerker deshalb eine feste Werkzeugliste: In einem Messlauf ohne MCP-Server startete er bei 18.000 statt 33.800 Tokens. Mit `POLIER_HANDWERKER=an` starten Subagenten ohne eigene Rolle als Handwerker; derselbe Messlauf bestätigt die Umlenkung. Was das über eine lange Sitzung spart, ist noch nicht gemessen. Eine Wortliste, die am Auftrag erkennen sollte, wer einen Browser oder MCP braucht, nahm in der Historie 235 Agenten ohne Not aus und lenkte trotzdem 7 falsch um; sie ist nicht eingebaut.

**Polier im Betrieb.** `python messung/betrieb.py` wertet die Bautagebücher aller Projekte aus der Historie aus und liest in den Sitzungsprotokollen nach, wie jede Rückfrage ausging: abgelehnt (sie hat etwas Ungewolltes verhindert) oder erlaubt (Bestätigung). Aufrufe, die du im Lauf unterbrochen hast, und Sperren durch Claude Codes eigene Regeln zählt es getrennt, sie sagen nichts über die Rückfrage. Dazu Eingriffe je Arbeitstag und wie viele Sitzungen mit roter Abnahme am Ende grün waren. Rückfragen, die mindestens fünfmal mit demselben Grund kamen und nie abgelehnt wurden, nennt das Skript als Kandidaten zum Lockern; gelockert wird nichts von selbst. Diese Zahlen entstehen erst im echten Gebrauch. Zwischenstand nach sechs Tagen in drei eigenen Projekten: 42 Rückfragen und eine Sperre, keine Rückfrage abgelehnt. 20 Rückfragen standen vor Releases und vor `ssh` an den eigenen Server, 20 vor dem Löschen von Ordnern und Zweigen beim Aufräumen. Die Sperre traf eigene Hilfsdateien, die Claude danach einzeln löschte. Verhindert hat Polier in dieser Zeit also nachweislich nichts, ein gefährlicher Befehl kam aber auch nicht vor. Die Rückfragen kosten dagegen Zeit, wenn niemand am Rechner sitzt: Bei 8 von 29 lagen mehr als fünf Minuten zwischen Aufruf und Ergebnis. Für immer gleiche, immer erlaubte Befehle gibt es deshalb `POLIER_FREIGEGEBEN`. Abnahme, Bauplan, Umfang und Rollen waren in keinem dieser Projekte in Gebrauch.

**Dauer der Hooks.** Derselbe Bericht zeigt, wie lange die Hooks liefen, so wie Claude Code es in den Sitzungsprotokollen festhält: je Hook die Anzahl, den Median, den Wert, unter dem 95 % liegen, und die Aufrufe, die ins Zeitlimit liefen. Im Protokoll stehen nur Aufrufe mit Ausgabe, der stille Normalfall fehlt. Die Desktop-App nennt dort statt des Befehls nur eine Nummer: Solche Aufrufe weist der Bericht getrennt aus, an den Stellen, an denen Polier einen Hook hat, sie können auch von einem anderen Plugin stammen. Ein stiller Durchlauf, direkt gemessen unter Windows: 117 bis 158 ms je Hook, davon rund 85 ms für die Shell und den Start von Python. Gefunden hat die Messung den Lageplan zum Auftrag: In echten Sitzungen in einem Projekt mit 834 Quelldateien dauerten die Hooks vor einem Subagenten-Start 4 bis 9 Sekunden, weil jede Datei neu gelesen wurde, und einer lief ins Zeitlimit von 15 Sekunden. Dann fallen auch Budget und Modellwahl aus. Seit 1.12.1 behält ein Index im Datenordner des Plugins Namen und Wörter je Datei, gelesen wird nur, was sich geändert hat: im selben Projekt 0,4 statt 1,2 Sekunden für den ganzen Hook, gemessen bei warmem Dateicache, bei gleicher Ausgabe. Das Lesen hat sechs Sekunden Zeit. Reicht das nicht, startet der Subagent ohne Lageplan, und der nächste Start liest weiter.

**Kontext und Pausen.** Jede Anfrage liest den ganzen Kontext wieder mit, und nach einer Pause von über einer Stunde ist der Cache abgelaufen: Die nächste Anfrage schreibt alles neu, zum doppelten Eingangspreis. In 102 eigenen Hauptsitzungen aus 59 Tagen geschah das 187 Mal, im Median mit 366.000 Tokens, und machte 12 % des Preisgewichts aus. Durchgerechnet am heutigen Verhalten von Claude Code (Komprimierung nahe 400.000 Tokens): Ein Neuanfang oder eine Komprimierung an jedem Zugende über 300.000 Tokens hätte bis zu 8,5 % der Eingangs-Tokens gespart, nach Preis 3,9 %, bei 2,8 Hinweisen je Tag. Das ist die Obergrenze, wenn jeder Hinweis befolgt wird; wie oft das geschieht, ist nicht gemessen. Claude Code fasst lange Gespräche im Leerlauf auch selbst zusammen (`idleCompaction`), das griff hier bei 7 von 32 Wiedereinstiegen über 200.000 Tokens. Was Polier nicht baut, weil die Historie keinen Bedarf zeigt: eine Sperre gegen doppelte Prüfläufe. In 4.535 Test-, Lint- und Build-Läufen kam kein einziger zweiter Lauf desselben Befehls auf unverändertem Stand vor, und die Abnahme prüft einen grünen Stand ohnehin nicht noch einmal.

**Grundlast.** `python messung/grundlast.py` zerlegt die erste Anfrage echter Sitzungen nach Herkunft. Was dort steht, schickt Claude Code bei jeder weiteren Anfrage wieder mit: Systemtext, Werkzeugschemata, die Listen der Skills, Agenten und nachladbaren Werkzeuge, Anleitungen der MCP-Server, eigene Anweisungsdateien und Kontext aus Hooks. In elf Sitzungen aus zwei Wochen in der Desktop-App startete eine Sitzung im Median bei 98.000 Tokens. Davon kamen 44.000 von Claude Code selbst und 2.700 aus eigenen Anweisungsdateien. Rund 45.000 kamen aus über 50 Plugins, Verbindern und MCP-Servern, 15 davon mit 1.000 Tokens oder mehr. Über die ganze Historie macht die Grundlast rund 24 % der Eingangs-Tokens aus: Je 10.000 Tokens, die du abschaltest, sind das rund 2 % weniger. Der Bericht nennt je Plugin und Verbinder, was es je Anfrage kostet. Abgeschaltet wird nichts, das entscheidest du. Die Tokens sind aus Zeichen umgerechnet und damit Näherungen. Was erst nach der ersten Anfrage geladen wird, fehlt. Sitzungen mit einem großen Anhang im ersten Auftrag bleiben außen vor.

**Mit und ohne Polier.** `python messung/messe.py` lässt dieselben Aufgaben mit und ohne Plugin laufen. Mit `--satz gross` kommen drei größere dazu (mehrere Dateien, Regeln mit Randfällen, eine Aufgabe, deren naheliegende Korrektur außerhalb des Umfangs liegt); gezählt werden dann auch Dateien, die außerhalb des Umfangs geändert wurden. Gemessen: fünf kleine Python-Aufgaben auf Haiku und die drei größeren auf Sonnet, je Variante gleiches Modell und gleicher Auftrag:

| Messung | Variante | Sofort grün | Korrekturrunden durch den Menschen | Kosten je Lauf (USD) |
| --- | --- | ---: | ---: | ---: |
| Tests liegen sichtbar im Projekt ([Details](messung/ergebnisse.md)) | ohne Polier | 15 von 15 | 0 | 0,0069 |
| | mit Polier | 15 von 15 | 0 | 0,0071 |
| Kriterien, die Claude nicht von selbst sucht ([Details](messung/ergebnisse-versteckt.md)) | ohne Polier | 8 von 10 | 2 | 0,0085 |
| | mit Polier | 10 von 10 | 0 | 0,0070 |
| Drei größere Aufgaben, Kriterien versteckt, Sonnet ([Details](messung/ergebnisse-gross-versteckt.md)) | ohne Polier | 14 von 15 | 1 | 0,1487 |
| | mit Polier | 15 von 15 | 0 | 0,1293 |
| Kontrolle: kleine Aufgaben, Kriterien versteckt, vier Läufe je Aufgabe ([Details](messung/ergebnisse-kontrolle.md)) | ohne Polier | 19 von 20 | 1 | 0,0072 |
| | ohne Polier, drei Zeilen in `CLAUDE.md` | 20 von 20 | 0 | 0,0064 |
| | mit Polier | 20 von 20 | 0 | 0,0068 |

Ehrlich gelesen: Wo Claude die Tests ohnehin selbst ausführt, ändert Polier nichts und kostet fast nichts. Wo Kriterien gelten, die Claude nicht von selbst prüft, spart es die Runde, in der du den Fehler zurückmelden müsstest. Bei den größeren Aufgaben auf Sonnet ist der Unterschied klein: eine gesparte Korrekturrunde in 15 Läufen, und die im Mittel 13 Prozent niedrigeren Kosten hängen zum Teil an einzelnen teuren Läufen ohne Polier; im Median sind es 7 Prozent (0,131 gegen 0,122 USD), bei fünf Läufen je Zelle kann das Zufall sein. In die Umfangs-Falle ist Sonnet in keiner Variante getreten, der Umfangs-Wächter hatte also nichts zu tun. Die Stichproben sind klein (fünf Läufe je Aufgabe und Variante), und eine lange Sitzung mit Komprimierung ist nicht gemessen.

Eine unabhängige Prüfung dieser Messungen (ein Agent ohne den Gesprächsverlauf, nur mit Repo und Rohdaten) kam zu einem härteren Urteil, und die Kontrollmessung gibt ihr recht. Erstens führt die versteckten Tests nur der Stop-Hook von Polier aus: Die Zeilen oben zeigen, dass der Hook läuft, nicht dass er anderen Wegen überlegen ist. Zweitens bekam die Variante ohne Polier keinen Hinweis auf Abnahme, Bauplan und Umfang. Mit drei Zeilen in `CLAUDE.md` war Claude auf diesen Aufgaben genauso oft sofort grün und genauso im Umfang wie mit Polier. Drittens sind die Unterschiede nicht gesichert (8 von 10 gegen 10 von 10: p = 0,24), und ohne Polier waren es an einem zweiten Messtag 19 von 20 statt 8 von 10: Die Streuung zwischen zwei Tagen ist größer als der gemessene Effekt. Was Polier über einen Hinweis hinaus tut, ist anhalten, wenn Claude ihn übergeht. Das kam in 35 Läufen mit Hinweis nie vor und ist damit nicht gemessen. Der Nutzen für andere Personen und Projekte ist nicht gezeigt.

**Kosten im Kontext.** Skills und Agenten belegen zusammen rund 350 Tokens je Anfrage (bis Version 1.10 waren es gemessen 320, die Werkzeugliste des Handwerkers kostet rund 30; bis Version 1.9 waren es 146, die drei Rollen-Agenten kosten 170; in Version 1.1 waren es 711). Vier der fünf Skills stehen nur dann im Kontext, wenn du sie aufrufst. Der Gutachter läuft auf Sonnet, liest eine fertig aufbereitete Änderungsdatei statt selbst zu suchen und antwortet in höchstens acht Befunden. Die Skizze entsteht aus einer kurzen JSON-Beschreibung statt aus geschriebenem HTML. Der Grundriss braucht zwei Runden statt vier. Die Fehlerausgabe der Abnahme ist auf rund 1.500 Tokens begrenzt. Hooks selbst kosten keine Tokens und brauchen 70 bis 90 ms je Aufruf.

## Grenzen

Polier ist eine Leitplanke, kein Tresor.

- Es erkennt nur, was es lesen kann. Programme mit eigenen Löschroutinen und Schlüssel ohne festes Muster, etwa ein beliebiges Passwort, rutschen durch.
- Befehle, die du selbst mit `!` in der Sitzung tippst, prüft es nicht.
- Eine unabhängige Code-Prüfung für Version 1.10 fand 20 Lücken. Geschlossen sind die meisten, offen bleiben: umbenannte Importe (`from shutil import rmtree as r`), `os.system` mit Windows-Befehlen, .NET-Aufrufe in PowerShell, `Get-ChildItem … | Remove-Item`, Git-Aliase mit Shell-Befehl, `aws s3api` und Schleifen, deren Werte nicht in der Zeile stehen (`for d in */`, `foreach ($j in $jobs)`): Dort fragt es. Schleifen über eine feste Liste löst es auf. Wer die Abnahme umgehen will, kann `.polier/abnahme.yaml` per Shell statt per Edit ändern.
- Die Schranke Umgehung kennt die Wege über Git und über Umgebungsvariablen. Einen Hook-Ordner leeren oder ein Hook-Werkzeug in seiner eigenen Konfiguration abschalten sieht sie nicht.
- Die Regel Prüfungen erkennt neue Skip-Markierungen und aufgeweichte CI-Schritte in Edit und Write. Gelöschte Tests und schwächere Assertions erkennt sie nicht.
- Die Rollen sind neu. Welchen Agenten Claude wählt, entscheidet es anhand der Beschreibung, erzwungen wird das nicht.
- Schreibschutz und Umfang gelten für die Werkzeuge Edit und Write, nicht für Umleitungen in der Shell.
- Die Schranke Pakete kennt npm, pnpm, yarn, bun, pip, uv, poetry und pipx. `npx`, `cargo`, `go get`, `gem` und Installationen aus Skripten prüft sie nicht. Sie vergleicht Namen mit dem Projekt und einer festen Liste verbreiteter Pakete. Sie prüft kein Paket auf Schadcode.
- Die kurze Form des Grundrisses ist neu und noch in keinem echten Projekt benutzt.
- Die Umfangsprüfung ist neu und lief noch nicht über echte Sitzungen. Sie fragt nur, sie sperrt nicht.
- Der Stand ist ein Auszug nach festen Regeln, keine Zusammenfassung. Er erkennt Überschriften wie „Stand“, „Nächste Schritte“ oder „Offene …“ und offene Kästchen. Notizen in anderer Form findet er nicht, und eine veraltete Notiz bleibt veraltet; Polier nennt ihr Alter und ob danach weitergearbeitet wurde, und lässt sie weg, wenn die Arbeit ihr laut Git mehr als 30 Tage voraus ist.
- Der Lageplan nennt nur, was auf oberster Ebene einer Datei definiert ist, erkannt an festen Mustern für gängige Sprachen. Projekte, deren Dateinamen nicht in rund 1.500 Zeichen passen (grob ab 80 Quelldateien), bekommen keinen ganzen. Gemessen ist er nur an Suchfragen in einem kleinen Projekt.
- Der Lageplan zum Auftrag vergleicht Wörter. Ein Auftrag, der den Code nur deutsch umschreibt, ohne ein Wort, das in Pfaden, Namen oder Inhalt vorkommt, bekommt keinen. Gemessen ist er an Suchaufträgen in einem Projekt, die Gewichte stammen aus der Historie einer Person.
- Der Index des Lageplans zum Auftrag gilt je Ordner: In einem frischen Worktree liest der erste Subagenten-Start alles neu. Er liegt lokal im Datenordner des Plugins (`CLAUDE_PLUGIN_DATA`) und enthält Namen und Wörter aus deinem Code. Wie viel er bei kaltem Dateicache spart, ist nicht gemessen.
- Stand und ganzer Lageplan sind für jeden Subagenten gleich, egal wofür er gestartet wurde.
- `POLIER_SUBAGENTEN_MODELL` gilt für die Typen `general-purpose`, `Explore` und `Plan`. Agenten aus Plugins behalten ihr eigenes Modell. Poliers Rollen-Agenten starten nie teurer als die Sitzung.
- `POLIER_HANDWERKER=an` gilt nur für `general-purpose`. Der Handwerker hat keinen Browser, keine MCP-Werkzeuge und keine Skills und startet keine Subagenten. Solche Teile meldet er als offen, die Sitzung erledigt sie dann selbst. In der Historie betraf das 11 % der Agenten.
- Die Einrichtung schützt ihren eigenen Weg, und der Schreibschutz fragt nach, wenn Claude Polier-Schalter per Edit oder Write in einer `.claude/settings.json` umstellt. Über die Shell bleibt dieser Weg offen. Eine Datei mit Kommentaren oder ungültigem JSON fasst die Einrichtung nicht an.
- Der Kontext-Hinweis kann nichts leeren oder zusammenfassen, das kann ein Hook nicht. Er liest die Größe aus dem Ende des Sitzungsprotokolls und sagt nichts darüber, ob deine Notizen den Stand wirklich tragen.
- Die Abnahme ist so gut wie ihre Kriterien. `/polier:statik` findet Kriterien, die immer grün sind.
- Die Belegprüfung sieht nur Befehle der Hauptsitzung. Was ein Subagent oder ein Hintergrundlauf geprüft hat, kann sie nicht belegen und bleibt dann still. Ob eine Aussage inhaltlich stimmt, prüft sie nicht.
- Die Messskripte unter `messung/` und die Texte der Skills selbst sind deutsch. Claude antwortet trotzdem in der Sprache der Person.

## Voraussetzungen

- Claude Code ab v2.1.295
- Python 3.9 oder neuer als `python3` oder `python`. Nur Standardbibliothek, keine Pakete.
- `git`

Zum Ausprobieren ohne Installation: `git clone https://github.com/zxprimez/polier.git`, dann `claude --plugin-dir ./polier`. In der Sitzung zeigt `/hooks` die Polier-Hooks.

## Entwicklung

```bash
python -m pip install ruff            # Linter und Formatter, nur für die Entwicklung
python -m ruff check .
python -m ruff format --check .
python -m unittest discover -s tests
```

Jeder Fehlalarm und jede gefundene Lücke wird ein neuer Fall in `tests/faelle_<schranke>.jsonl`. Das Format beschreibt der Kopf von `tests/test_bauaufsicht.py`. Aufbau und Regeln stehen in [`AGENTS.md`](AGENTS.md).

## Stand

Version 1.13. Deutsch und Englisch. Bauaufsicht, Schreibschutz, Umfang, Agentenbudget, Rollen, Komprimierung, Stand, Lageplan (ganz und zum Auftrag), Subagenten-Kontext, Modellwahl für Subagenten, Grundriss, Skizze, Statik, Abnahme, Gutachter, Belege, Bericht, Einrichtung, Kontext-Hinweis und Kolonne sind fertig. Offen: eine Ausgabe für Codex, Messaufgaben, bei denen ein Hinweis in `CLAUDE.md` nicht reicht, und Rückmeldungen von Leuten, die Polier in echten Projekten nutzen. Fehler und Fehlalarme bitte als [Issue](https://github.com/zxprimez/polier/issues) melden, am besten mit dem Befehl und der Zeile aus dem Bautagebuch.

## In English

Polier is a Claude Code plugin in German. It interviews you before building and writes a spec with machine-checkable acceptance criteria, blocks shell commands that would destroy uncommitted work, commit secrets, wipe databases or publish without asking, keeps Claude from reporting "done" while any acceptance command fails, and flags claims such as "tests pass" that nothing in the session backs up. The guards are hooks, not prompts. Free, Apache-2.0, no telemetry, no network access.

## Lizenz

[Apache-2.0](LICENSE)
