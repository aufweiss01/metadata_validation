# Offene Punkte - Modul E

## Regel 10 (translation-status/Ausgangsmodul): Pfad-Ableitung noch nicht verbindlich
metadata_rules.sch leitet den Pfad des Ausgangsmoduls aus dem
Uebersetzungspfad ab (Ersetzung "translations/[lang]/" -> "docs/"),
basierend auf der v8-Vorgaenger-Konvention. Modul L
(content_translation), das diese Struktur verbindlich festlegt,
existiert noch nicht. Nach Erstellung von L gegenpruefen und ggf.
anpassen.

## Kernmodell-Tabelle: Feld "product" nicht gelistet
Rueckmeldung an Planungs-Chat (aus v8-Uebertrag): Die
Kernmodell-Tabelle (v8 Abschnitt 9) listet das per DITAVAL an
beliebigen Elementen verwendbare @product-Attribut nicht. Ggf. in
kuenftiger Protokollversion ergaenzen.

## ISO-Schematron-Skeleton auf Commit-SHA gepinnt statt Tag/Release
Schematron/schematron bietet keine offiziellen Versions-Tags fuer
diese vier Dateien. Aktuell auf Commit 77dcd36c gepinnt (Stand
dieses Chats, Byte-Identitaet mit den hier getesteten Dateien
verifiziert). Bei Bedarf (z. B. Bugfix im Skeleton) manuell auf
neueren Commit umstellen und erneut gegen die Testfaelle pruefen.

## Unit-Tests fuer validate_metadata.py und parse_svrl.py stehen noch aus
tests\ wurde angelegt, aber test_validate_metadata.py und
test_parse_svrl.py sind noch nicht geschrieben (naechster
Arbeitsschritt). Die zugrundeliegende Logik wurde bereits manuell
gegen 14 Testdateien (alle 13 Regeln + gueltiger Fall) sowie
A-Override und fehlende-Datei-Warnung verifiziert (nach Korrektur
der Override-Richtung auf "A gewinnt", Protokoll v15, per
synthetischem Merge-Testfall erneut geprueft). Catalog-Aufloesung
(xmlcatalog -> xmllint --dtdvalid, Protokoll v21 Abschnitt 6)
ebenfalls manuell verifiziert: gueltige/ungueltige valuelists.xml
sowie nicht aufloesbarer Catalog-Eintrag, alle drei Faelle mit dem
erwarteten Ergebnis.

## End-to-End-Test des repo-uebergreifenden Aufrufs steht noch aus
Der eigentliche Aufruf von A oder B per "uses: ^<org^>/
metadata_validation/.github/actions/validate@v1.0.0" konnte
bisher nicht gegen zwei echte GitHub-Repos getestet werden -
insbesondere die realen Downloads (Saxon, Schematron-Skeleton)
sowie der xmllint-/xmlcatalog-Installationsschritt liefen bisher
nur in der Sandbox, nicht in einer echten GitHub-Actions-Umgebung.

## Python 3.14 noch nicht real verifiziert
validate_metadata.py und parse_svrl.py wurden mit Python 3.12
entwickelt und getestet (Sandbox-Einschraenkung), action.yml
pinnt aber verbindlich Python 3.14. Vor produktivem Einsatz mit
3.14 real gegenpruefen.
