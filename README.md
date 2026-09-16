# metadata_validation

Modul E aus dem modularisierten DITA-Dokumentenmanagement
(Konfigurationsprotokoll v15, Abschnitt 7). Prüft Metadaten in
DITA-Topics aus A(+B) bzw. aus B allein gegen `schematron/metadata_rules.sch`,
das seine erlaubten Werte aus `metadata/valuelists.xml` (A und ggf. B)
liest statt sie fest im Regelcode zu führen. Prüft dabei
`metadata/valuelists.xml` selbst (Struktur und Inhalt) vollständig.

## Wofür dieses Repo zuständig ist – und wofür nicht

- **Zuständig:** Pflichtfeld-Prüfung im Prolog (`audience`,
  `lifecycle-stage`, `status`), Werteabgleich gegen `valuelists.xml`
  (13 Schematron-Regeln), feldweiser Merge der Wertelisten aus A/B,
  Struktur- und Inhaltsprüfung von `valuelists.xml` selbst (eigene DTD).
- **Nicht zuständig:** DITA-Content-DTD-Validierung (Modul C),
  Linkprüfung (Modul D), Terminologie (Modul F), Gestaltungswerte/PDF-
  oder HTML-Publikation (Module G, H).

## Struktur

```
metadata_validation/
├── README.md                            ← diese Datei
├── OPEN_ISSUES.md                       ← echte offene Punkte, keine geloesten Design-Fragen
├── .gitignore
├── .github/actions/validate/
│   ├── action.yml                       ← Composite Action, von A/B aufgerufen
│   ├── validate_metadata.py             ← Ablaufsteuerung: DTD-Pruefung, Merge A/B, Schematron-Kompilierung, Pruefung
│   └── parse_svrl.py                    ← SVRL-Ergebnis (Saxon) zu Fehler-/Warnungstexten
├── schematron/
│   ├── metadata_rules.sch               ← 13 Regeln (Pflichtfelder + Werteliste-Abgleich)
│   ├── valuelists.dtd                   ← eigene DTD (Struktur von metadata/valuelists.xml)
│   └── catalog.xml                      ← loest den blossen Namen "valuelists.dtd" lokal auf
└── tests/                                ← angelegt, automatisierte Tests noch nicht geschrieben (siehe OPEN_ISSUES.md)
```

## Aufruf aus A oder B

```yaml
- uses: <org>/metadata_validation/.github/actions/validate@v1.0.0
  with:
    pfad-a: .                              # Repo-Wurzel A (project_content), Default '.'
    pfad-b: ''                              # Repo-Wurzel B (shared_content), optional, leer = nur A
```

Die Versionsnummer (`@v1.0.0`) wird von der aufrufenden Pipeline (A
**und** B) explizit eingetragen – nie automatisch auf den neuesten Stand
aktualisiert (Konfigurationsprotokoll Abschnitt 6).

## Wichtige praktische Hinweise

**Override-Richtung ist "A gewinnt", nicht "B gewinnt".** Bei
Feld-Überschneidung in `valuelists.xml` setzt sich der Wert aus A durch
– verbindliches, feldweises Override-Muster für E, G und H
(Konfigurationsprotokoll v15, Abschnitt 4/6; **korrigiert gegenüber
v14**, dort galt noch "B gewinnt"). Praktisch: `merge_valuelists()`
verarbeitet die Repo-Pfade weiterhin in der Reihenfolge A zuerst, B
danach, übernimmt ein Feld aber nur beim *ersten* Vorkommen – also aus
A. Kommt ein Feld nur in A oder nur in B vor, gilt dieser Wert
unverändert; nur bei echter Überschneidung gewinnt A.

**Ein DTD-Verstoß in `valuelists.xml` blockiert (Exit-Code 1), eine
fehlende Datei nur eine Warnung.** Anders als bei den TBX-Dateien in F
oder `design-values.xml` in G/H ist ein Struktur-Verstoß gegen
`valuelists.dtd` bei E ein blockierender Fehler. Fehlt die Datei in A
komplett, obwohl E eingebunden ist, gibt es dagegen nur eine Warnung,
die Metadaten-Prüfung wird dann übersprungen (sonst würde `$vl` leer
sein und jede Wert-Regel fälschlich als Verstoß melden).

**Catalog-Auflösung zweistufig, nicht über `xmllint --valid --catalogs`**
(Konfigurationsprotokoll v21, Abschnitt 6 – nachgezogen aus dem
Prüf-Chat, zuvor direkt übergebener Pfad). Bekannte libxml2-Einschränkung
bei relativen `SYSTEM`-IDs, analog zu F und G:
`validate_metadata.py` löst den DTD-Namen zuerst per `xmlcatalog` gegen
`schematron/catalog.xml` auf, validiert dann per `xmllint --dtdvalid` mit
dem aufgelösten Pfad. `--valuelists-dtd` (Direktpfad) entfällt dadurch,
die Composite Action übergibt stattdessen `--catalog`.

**Stub-Erkennung:** Eine `valuelists.xml`, die nach dem Merge kein
einziges `<valuelist>`-Element enthält (typisch: noch im
Stub-Zustand mit nur `<valuelist-set><!-- TODO ... --></valuelist-set>`),
wird wie "fehlt" behandelt – Warnung statt Abbruch, Prüfung wird
übersprungen. DTD-gültig, aber inhaltlich leer ist von einer "echten"
Datei sonst nicht unterscheidbar (Fund aus dem Prüf-Chat, empirisch
bestätigt).

**Alle 13 Regeln sind als `<assert>` formuliert**, lösen bei Verstoß
also einen blockierenden Fehler aus. `parse_svrl.py` unterstützt auch
`successful-report`-Warnungen technisch, aktuell ist aber keine Regel
als `<report>` (Warnung) formuliert.

**Regel 10 (`translation-status`) ist an das noch fehlende Modul L
gekoppelt.** Die Pfad-Ableitung des Ausgangsmoduls aus dem
Übersetzungspfad basiert auf der v8-Vorgänger-Konvention und ist noch
nicht gegen Modul L (`content_translation`) gegengeprüft. Details in
`OPEN_ISSUES.md`.

**Saxon-HE 12.9 + xmlresolver 5.2.2 (nicht `saxonche`), Java 21.** Das
ISO-Schematron-Skeleton wird bei jedem Lauf auf einen festen
Commit-SHA (`77dcd36c`) heruntergeladen, nicht auf den beweglichen
Branch `master` – Schematron/schematron bietet keine offiziellen
Versions-Tags für diese vier Dateien.

**`xmllint`/`xmlcatalog` werden für die DTD-Prüfung von `valuelists.xml`
benötigt** (Paket `libxml2-utils`). Die Composite Action installiert
beide bei Bedarf automatisch; für lokale Testläufe außerhalb der
Pipeline müssen sie manuell vorhanden sein.

**Vor produktivem Einsatz noch zu erledigen** (Details in
`OPEN_ISSUES.md`): automatisierte Unit-Tests für `validate_metadata.py`
und `parse_svrl.py` (bisher nur manuell gegen 14 Testdateien
verifiziert), Verifikation unter Python 3.14 (entwickelt/getestet mit
3.12), sowie der komplette repo-übergreifende Aufruf aus einem echten
A- oder B-Repo.

## Manuelle Prüfung lokal ausführen

Automatisierte Tests stehen noch aus (siehe `OPEN_ISSUES.md`). Bis
dahin lässt sich `validate_metadata.py` direkt aufrufen:

```
python .github/actions/validate/validate_metadata.py \
  --input <pfad-zu-A> [<pfad-zu-B>] \
  --schema schematron/metadata_rules.sch \
  --catalog schematron/catalog.xml \
  --saxon-classpath <Saxon-HE.jar>:<xmlresolver.jar>:<xmlresolver-data.jar> \
  --skeleton-dir <ordner-mit-4-iso-schematron-xsl-dateien> \
  --parse-svrl .github/actions/validate/parse_svrl.py
```

Benötigt lokal installiert: Python 3.14, Java 21 (für Saxon), `xmllint`/
`xmlcatalog` (`libxml2-utils`).
