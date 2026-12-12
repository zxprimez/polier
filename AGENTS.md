# Polier

Claude-Code-Plugin: Bauplan (Grundriss), Bauaufsicht (Hooks, die verlustträchtige Befehle stoppen) und Abnahme (Stop-Hook prüft Kriterien).

## Befehle

```bash
python -m ruff check .                 # Lint
python -m ruff format --check .        # Format
python -m unittest discover -s tests   # Tests, inkl. aller Fallsammlungen (rund 2 Minuten)
claude --plugin-dir .                  # Plugin in einer echten Sitzung ausprobieren
claude plugin validate .               # Manifest, Hooks und Skills prüfen
python messung/rueckschau.py           # Schranken über die eigene Befehlshistorie laufen lassen
python messung/betrieb.py              # Bautagebücher aller Projekte auswerten, Ausgang der Rückfragen und Dauer der Hooks nachlesen
python messung/grundlast.py            # erste Anfrage echter Sitzungen nach Herkunft zerlegen: was kostet jedes Plugin je Anfrage
python hooks/stand.py .                # zeigen, welchen Stand Claude beim Sitzungsstart bekäme
python hooks/lageplan.py .             # zeigen, welchen Lageplan Claude und Subagenten bekämen
python hooks/lageplan.py . "Auftrag"   # zeigen, welche Auswahl ein Subagent zu diesem Auftrag bekäme
```

Lint, Format und Tests müssen grün sein, bevor etwas nach `main` geht.

## Aufbau

- `hooks/hooks.json`: verdrahtet `SessionStart`, `SubagentStart`, `PreToolUse` (Bash/PowerShell, Edit/Write und Agent/Task), `PreCompact` und `Stop`.
- `hooks/bauaufsicht.py`: Einstieg für Bash und PowerShell. Fragt alle Schranken, wählt das schwerste Urteil, schreibt das Bautagebuch, kennt `POLIER_MODUS`.
- `hooks/befehl.py`: zerlegt Befehle in `Teil`e und eingebetteten `Code`, auch aus `$(...)`, `bash -c`, Skripten, Heredocs und PowerShell-Here-Strings. Löst Variablen aus derselben Zeile auf und schreibt Schleifen über eine feste Liste aus (`entrolle`). Committete, unveränderte Skripte werden nicht durchsucht.
- `hooks/schranke_*.py`: je `NAME`, `URTEIL` (Standardurteil), `AUSWEG` und eine oder mehrere von `pruefe_teil(teil)`, `pruefe_code(code)`, `pruefe_alle(teile, kontext)`. Rückgabe: `None`, ein Grund (bekommt das Standardurteil) oder `(urteil, grund)`.
- `hooks/schranke_loeschen.py`: urteilt danach, ob ungesicherte Arbeit verloren ginge (`bewerte_ziel`), nicht nach der Form des Befehls.
- `hooks/schranke_deploy.py`: fragt vor Veröffentlichen und vor fremden Rechnern. Ausnahmen nur über die Umgebung: `POLIER_VERTRAUTE_HOSTS` (`_vertraut`) und `POLIER_FREIGEGEBEN` (`_freigegeben`, immer Programm plus Unterbefehl).
- `hooks/schranke_pakete.py`: fragt bei `npm install x`, `pip install x` und Verwandten, wenn `x` weder im Manifest oder Lockfile des Projekts steht (`_deklariert`) noch in `BEKANNT` oder unter `SCOPES`. Ohne Netz. Neue Namen in `BEKANNT` nur, wenn es das Paket sicher gibt und es verbreitet ist.
- `hooks/schranke_umgehung.py`: fragt bei `--no-verify`, bei `HUSKY=0`, `LEFTHOOK=0` und `SKIP=…` vor einem Git-Befehl, der Hooks auslöst (`MIT_HOOKS`, `SCHALTER`), und bei einem `core.hooksPath` ins Leere. Liest Optionen ohne die Werte anderer Optionen (`_optionen`): `-m "--no-verify"` ist eine Nachricht.
- `hooks/schreibschutz.py`: fragt nach bei Edit/Write auf `.env`, Schlüsseldateien, committete Abnahme und committete Migrationen, bei Dateien, die zu keinem Muster in `.polier/umfang.txt` passen (`ausserhalb_umfang`), und wenn eine Änderung einen Test überspringt oder eine Prüfung scheitern lässt, die das vorher nicht tat (`weniger_pruefung`, Regel „Prüfungen“). Fragt auch, wenn eine Änderung Polier-Schalter in einer `.claude/settings.json` umstellt (`polier_schalter`, Regel „Schalter“): Sonst könnte Claude lockernde Schalter an der Einrichtung vorbei selbst eintragen.
- `hooks/agentenbudget.py`: der eine PreToolUse-Hook für Agent/Task. Zählt die Subagenten-Starts der Hauptsitzung im Protokoll und fragt beim elften, einundzwanzigsten und so weiter (`rueckfrage`, `POLIER_AGENTEN_MAX`, die Kolonne ist ausgenommen). Hängt in großen Projekten den Lageplan zum Auftrag an den Auftrag (`mit_lageplan`) und setzt das Modell aus `POLIER_SUBAGENTEN_MODELL`, nie auf ein teureres (`wunschmodell`). Mit `POLIER_HANDWERKER=an` startet ein Aufruf ohne eigene Rolle als `polier:handwerker` (`als_handwerker`). Alles über `updatedInput`, das die ganze Eingabe ersetzt: deshalb ein Hook, nicht drei. Die Rollen-Agenten aus `ROLLEN` starten höchstens auf dem Modell der Sitzung.
- `hooks/komprimierung.py`: PreCompact, schreibt als Klartext auf stdout, was die Zusammenfassung behalten soll. Nur mit Bauplan.
- `hooks/sitzungsstart.py`: SessionStart und SubagentStart. Kurzer Hinweis auf Bauplan, Abnahme und Umfang, nur wenn `.polier/grundriss.md` existiert. Dazu der Stand aus `stand.py` und der Lageplan aus `lageplan.py`, auch ohne Bauplan (`POLIER_STAND=aus`, `POLIER_LAGEPLAN=aus`). Subagenten bekommen Umfang, Stand und Lageplan mit dem Satz, dass ihr Auftrag der aus der Anweisung bleibt (`fuer_subagent`, `POLIER_SUBAGENTEN=aus`); der Gutachter bekommt nichts.
- `hooks/lageplan.py`: Karte des Codes nach festen Regeln (`dateien`, `namen`, `karte`, `lageplan`), höchstens `GRENZE` Zeichen. Kein Lageplan unter `AB` Quelldateien und wenn schon die Dateinamen nicht passen. Für solche Projekte `zum_auftrag`: wählt nach den Wörtern eines Auftrags (`waehle`, `genannte`, `FUELLWOERTER`), Pfad und Namen zählen ganz, der Inhalt halb. Der Lageplan zum Auftrag liest über einen Index im Datenordner des Plugins (`index_datei`, `CLAUDE_PLUGIN_DATA`) nur geänderte Dateien und hört nach `ZEIT` Sekunden auf: lieber kein Lageplan als ein Hook im Zeitlimit, dann fielen Budget und Modellwahl mit aus.
- `hooks/stand.py`: Auszug aus vorhandenen Notizen nach festen Regeln (`auszug`, `kandidaten`, `stand`), höchstens `GRENZE` Zeichen. Quellen: Projektordner, `docs/`, `notes/`, `notizen/`, `.polier/` und die Pfade in `.polier/notizen.txt`. Eine Notiz, der die Arbeit laut Git mehr als 30 Tage voraus ist, fällt weg (`letzte_arbeit`, zählt auch Repos direkt unter dem Projektordner).
- `hooks/abnahme_stop.py`: führt `.polier/abnahme.yaml` aus, blockiert bei Rot (höchstens 3 Mal pro Sitzung), merkt sich den letzten grünen Stand, pausiert bei `.polier/grundriss.entwurf` und `.polier/kolonne.laeuft`, verlangt bei großen Änderungen einmal den Gutachter und ruft danach die Belegprüfung auf. Am Ende eines Zugs mit mehr als `KONTEXT_AB` Tokens im Kontext bekommt die Person einmal je Überschreitung einen Hinweis zum Neuanfang (`kontext`, `kontext_hinweis`, `POLIER_KONTEXT_AB`), nur als `systemMessage`, nie an Claude.
- `hooks/belege.py`: vergleicht die Schlussnachricht mit dem Sitzungsprotokoll. `FEHLT` (kein Beleg) wird gemeldet, `VERALTET` (Beleg vor der letzten Code-Änderung) nur protokolliert. `POLIER_BELEGE` = melden | sperren | aus.
- `hooks/gutachten.py`: schreibt `.polier/aenderung.diff` für den Gutachter, mit neuen Importen ohne Deklaration.
- `hooks/sprache.py`: `t("deutsch", "english")` und `sprache()`. `POLIER_SPRACHE=de|en`, sonst die Sprache des Systems (Deutsch auf einem deutschen System, sonst Englisch). Bewusst winzig wie das Tagebuch.
- `hooks/tagebuch.py`: eine Zeile ins Bautagebuch, mit Sitzung und Aufruf aus der Hook-Eingabe. Bewusst winzig, damit jeder Hook es billig laden kann.
- `skills/`: `grundriss` (Entwurf zuerst, Vorlagen deutsch und als `*.en.*` englisch, `aenderung.md` als kurze Form für Arbeit an bestehendem Code), `skizze` (`skizze.py` baut HTML aus `.polier/skizze.json`), `statik` (`statik.py` prüft das Mechanische, kennt die deutschen und die englischen Überschriften; ein Grundriss mit Abschnitt „Ist“ ist eine Änderung, die Dateien dort müssen existieren), `kolonne`, `bericht` (`bericht.py` wertet das Bautagebuch aus), `einrichtung` (`einrichtung.py` zeigt die Schalter aus `SCHALTER` und trägt sie unter `env` in die `settings.json` ein: Vorschau ohne `--schreiben`, Sicherung daneben, alles andere bleibt; was eine Prüfung lockert (`lockert`), schreibt es nur in einem Terminal nach Rückfrage). Nur `grundriss` darf das Modell von selbst aufrufen.
- `agents/gutachter.md`: kalter Prüf-Subagent auf Sonnet, ohne Shell und ohne CLAUDE.md, liest `.polier/aenderung.diff` und den Grundriss.
- `agents/handwerker.md` (Opus, baut Code), `agents/rechercheur.md` (Sonnet, liest nur, belegt jede Aussage), `agents/schreiber.md` (Haiku, Texte, kein Code): die Rollen. Das `model` dort und `ROLLEN` in `agentenbudget.py` müssen übereinstimmen, `test_budget.py` prüft das. Jede Rolle braucht eine feste Werkzeugliste (`tools`), auch das prüft der Test: Ohne sie lädt ein Agent jedes Werkzeugschema und die Skill-Liste und startet mit einem Vielfachen an Kontext.
- `messung/`: `messe.py` (mit/ohne Plugin, kostet Tokens; `--satz gross` nimmt `aufgaben-gross/`, Aufgaben dürfen `grundriss.md` und `umfang.txt` mitbringen; `--varianten ohne,hinweis,polier` nimmt die Kontrolle dazu: ohne Plugin, aber mit den Zeilen aus `HINWEISE` in `CLAUDE.md`), `rueckschau.py` (Schranken über die lokale Befehlshistorie, mit `--belege` die Belegprüfung über alle Schlussnachrichten, mit `--kontext` Ergebnistext je Werkzeug, wiederholtes Lesen und Subagenten je Sitzung, mit `--erkundung` das Lesen vor der ersten Änderung, mit `--subagenten` was Subagenten in den Kontext holen, mit `--auftrag` ob der Lageplan zum Auftrag die Dateien trifft, die ein Subagent dann las, kostenlos), `betrieb.py` (alle Bautagebücher der Historie, Ausgang jeder Rückfrage aus den Protokollen, immer erlaubte Rückfragen als Kandidaten zum Lockern, dazu die Dauer der Hooks aus den Protokollen (`dauern`: mit Befehl sicher, mit „command hook N“ nur der Stelle nach), kostenlos). `grundlast.py` (erste Anfrage jeder Sitzung aus den Protokollen, nach Herkunft geteilt: Claude Code selbst, je Plugin, je Verbinder oder Server, eigene Anweisungen, Polier; Zeitraum nach Starttag, Messläufe in Temp-Ordnern nur mit `--messlaeufe`, kostenlos). Die Skripte laufen nicht in den Tests, ihre Funktionen schon (`test_betrieb.py`, `test_messaufgaben.py`, `test_grundlast.py`).
- `.claude-plugin/`: `plugin.json` und `marketplace.json`. Version dort und in `pyproject.toml` gleich halten.

## Regeln

- Hooks: Python 3.9+, nur Standardbibliothek, kein Netzwerk. Stdin als UTF-8-Bytes lesen, JSON-Ausgabe als ASCII (Windows-Konsolen nutzen sonst cp1252).
- Urteile: `deny` nur, wenn ungesicherte Arbeit verloren ginge und Claude sie selbst sichern kann, oder bei Katastrophen. `ask`, wenn etwas nicht prüfbar ist. Im Zweifel `ask` statt `deny`, aber nie durchwinken.
- Unlesbare Hook-Eingaben enden mit Exit-Code 2; die Bauaufsicht hat in `hooks.json` `"onFailure": "block"`.
- Hook-Befehle in `hooks.json`: `python3 "…" || python "…"` mit `${CLAUDE_PLUGIN_ROOT}` in Anführungszeichen, damit Windows ohne `python3` und Pfade mit Leerzeichen funktionieren.
- Kontext sparen: Skills, die nur per Befehl gebraucht werden, bekommen `disable-model-invocation: true`. Beschreibungen kurz halten. Was ein Hook oder Skript erledigen kann, gehört nicht in einen Prompt: Skripte bauen und prüfen, das Modell beschreibt und entscheidet. Jeder Skill begrenzt seine eigene Antwort. Nach Änderungen an Skills oder Agenten die Grundlast nachmessen (README, Abschnitt Belege).
- Hooks schnell halten: teure Module (`subprocess`, `hashlib`, die Schranken) erst dort importieren, wo sie gebraucht werden. Der Normalfall eines Hooks endet ohne sie.
- Neue Prüfungen erst über die echte Historie laufen lassen (`messung/rueckschau.py`), bevor sie sperren dürfen. Beide bisherigen Prüfungen hatten in der ersten Fassung fast nur Fehlalarme.
- Skripte, die Text ausgeben, stellen stdout auf UTF-8 um (`sys.stdout.reconfigure`), sonst kommen Umlaute unter Windows kaputt an.
- Jede Schranke hat eine Fallsammlung `tests/faelle_<schranke>.jsonl` mit mindestens 100 Fällen; jeder Fehlalarm und jede Lücke wird ein neuer Fall. Vor größeren Änderungen an einer Schranke `messung/rueckschau.py` laufen lassen.
- Test- und Messläufe mit `claude -p` nie mit Befehlen, die echten Schaden anrichten, falls der Hook versagt, und immer mit dem Abschottungs-Prompt aus `messung/messe.py`.
- Keine echten oder echt aussehenden Schlüssel ins Repo: Testschlüssel nur als Platzhalter wie `<<AWS>>`, die der Test zur Laufzeit baut.
- Sperrgründe sachlich formulieren und immer einen sicheren Ausweg nennen.
- Jeder Text, den Claude oder die Person liest, steht an seiner Stelle in beiden Sprachen: `t("deutsch", "english")`. Kennungen bleiben deutsch und in jeder Sprache gleich: `NAME` der Schranken, die Felder im Bautagebuch, Regelnamen, YAML-Schlüssel. Für die englische Anzeige gibt es `NAME_EN` und `REGEL_EN`. Kein Code darf einen übersetzten Text suchen oder vergleichen.
- Tests laufen fest auf Deutsch und ohne die `POLIER_*`-Einstellungen der Person, die sie startet: Jede Testdatei, die Hooks lädt oder aufruft, importiert vorher `tests/testumgebung.py` (direkt oder über `test_schreibschutz`), Englisch prüft `tests/test_sprache.py` in Unterprozessen. Die Messskripte laufen aus demselben Grund fest auf Deutsch.
- `README.md` und `README.en.md` haben dieselben Abschnitte. Wer eine ändert, zieht die andere mit.
- Keine Texte, Skill-Namen oder Begriffe aus Code Guardian oder precoder.ai übernehmen.
- Ein neuer Schalter `POLIER_*` kommt in `SCHALTER` in `skills/einrichtung/einrichtung.py` und in die Tabelle beider READMEs, `test_einrichtung.py` prüft beides. Lockert oder schaltet er eine Prüfung ab, gehört das dort in die lockernden Werte: Solche Schalter darf kein Skript für das Modell setzen.
