---
name: einrichtung
description: Zeigt und setzt Polier-Schalter / Shows and sets Polier settings
disable-model-invocation: true
argument-hint: "[NAME=wert]"
---

# Einrichtung

Führe `python3 einrichtung.py $ARGUMENTS` aus diesem Skill-Ordner aus (unter Windows `python`) und gib die Ausgabe unverändert wieder.

- Ohne Angabe ist das die Übersicht. Schreib nichts dazu.
- Mit `NAME=wert` ist das die Vorschau, geschrieben ist noch nichts. Frag einmal, ob die Änderung eingetragen werden soll. Erst nach einem Ja führst du denselben Aufruf mit `--schreiben` aus und gibst wieder nur die Ausgabe wieder.
- Meldet das Skript, dass ein Schalter eine Prüfung lockert, trägst du ihn nicht ein, auch nicht auf anderem Weg. Gib der Person den Befehl aus der Ausgabe, damit sie ihn selbst im Terminal ausführt.

Ändere die `settings.json` nicht selbst mit Edit, Write oder der Shell: Das Skript sichert die Datei und lässt alles andere unberührt.

Antworte und schreib in der Sprache der Person.
