#!/usr/bin/env python3
"""
validate_metadata.py - Modul E (metadata_validation)

DTD-Struktur-Pruefung von valuelists.xml, technischer Hintergrund:
  xmllint validiert relative SYSTEM-IDs (wie sie valuelists.xml verwendet)
  NICHT zuverlaessig ueber "xmllint --valid --catalogs" - libxml2 loest
  die relative SYSTEM-ID vor dem Catalog-Lookup gegen den Pfad der
  gepruefeten Datei auf, wodurch kein Catalog-Eintrag mehr trifft (real
  bei F verifiziert, siehe modul_f_struktur.md; identisches Vorgehen jetzt
  auch bei E - Protokoll v21 Abschnitt 6, Nachzieh-Auftrag aus dem
  Pruefchat, siehe modul_e_struktur.md). Stattdessen zweistufig:
    1. xmlcatalog <catalog.xml> "valuelists.dtd"
       -> loest den blossen Namen ueber den Catalog auf E's echte lokale
          DTD-Kopie auf (das ist der eigentliche Catalog-Einsatz,
          Abschnitt 6)
    2. xmllint --dtdvalid <aufgeloester Pfad> <valuelists.xml-Datei>
       -> eigentliche DTD-Validierung mit explizitem Pfad
  Anders als bei F (dort immer nur Warnung) blockiert ein DTD-Verstoss bei
  E weiterhin (Exit-Code 1) - an diesem Verhalten aendert die Catalog-
  Umstellung nichts, nur die Art, wie der DTD-Pfad ermittelt wird.

Prueft Metadaten (Struktur + Inhalt) in DITA-Topics aus A und ggf. B gegen
metadata_rules.sch, das seine erlaubten Werte aus metadata/valuelists.xml
liest statt sie fest im Regelcode zu fuehren (Protokoll v14 Abschnitt 7,
Modul E). Wertet feldweise aus - A gewinnt bei Ueberschneidung (Protokoll
v15 Abschnitt 4/6; korrigiert gegenueber v14, dort noch "B gewinnt").

Ablauf:
  1. metadata/valuelists.xml je Repo (A, ggf. B) gegen valuelists.dtd
     pruefen (Catalog-Aufloesung zweistufig, siehe oben, dann
     xmllint --dtdvalid).
  2. Feldweise mergen (A ueberschreibt B) -> merged/valuelists.xml,
     abgelegt NEBEN der kompilierten validator.xsl (Design-Entscheidung,
     siehe modul_e_struktur.md: document() in metadata_rules.sch loest
     relativ zum Ort der validator.xsl auf, nicht zum Arbeitsverzeichnis
     des Saxon-Aufrufs - xsl:param-Weitergabe funktioniert nicht mit dem
     Standard-ISO-Schematron-Skeleton).
  3. metadata_rules.sch dreistufig zu validator.xsl kompilieren
     (iso_dsdl_include -> iso_abstract_expand -> iso_svrl_for_xslt2).
  4. Jede .dita-Datei in den Input-Repos gegen validator.xsl pruefen,
     SVRL-Ergebnis an parse_svrl.py (Subprozess, siehe dort) uebergeben.

Fehlt metadata/valuelists.xml in A vollstaendig (nicht nur als Stub):
Warnung statt Abbruch (Protokoll Abschnitt 7, Modul E) - die Schematron-
Pruefung wird dann uebersprungen, da $vl sonst leer waere und JEDE
Wert-Regel faelschlich als Verstoss melden wuerde (eigene Design-
Entscheidung, siehe modul_e_struktur.md - im Protokoll nicht bis auf
dieses Detail spezifiziert).

Aufruf:
    python validate_metadata.py --input <repo-A> [<repo-B>] \\
        --schema <pfad-zu-metadata_rules.sch> \\
        --catalog <pfad-zu-catalog.xml> \\
        --saxon-classpath <saxon.jar:xmlresolver.jar:xmlresolver-data.jar> \\
        --skeleton-dir <ordner-mit-4-iso-schematron-xsl-dateien> \\
        --parse-svrl <pfad-zu-parse_svrl.py>

Exit-Code:
    0 - keine Fehler (ggf. Warnungen moeglich, blockieren nicht)
    1 - mindestens ein Fehler (failed-assert) gefunden
    2 - Aufruffehler (Pfad fehlt, Kompilierung fehlgeschlagen, Catalog
        kann valuelists.dtd nicht aufloesen, xmllint/xmlcatalog/java
        nicht gefunden)
"""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

VALUELISTS_DTD_SYSTEM_ID = "valuelists.dtd"
ECHTE_FEHLER_MARKER = ("validity error", "does not validate against")


def resolve_dtd_pfad(catalog_pfad):
    """
    Loest VALUELISTS_DTD_SYSTEM_ID ueber den XML-Catalog auf den
    tatsaechlichen lokalen Pfad von E's DTD-Kopie auf. Bricht mit einer
    klaren Meldung ab, wenn der Catalog den Namen nicht kennt oder
    xmlcatalog fehlt - das ist ein Konfigurationsfehler von E selbst,
    keine valuelists.xml-Warnung. Identisches Muster wie F
    (resolve_dtd_pfad) und G (resolve_dtd_path), siehe Docstring oben.
    """
    try:
        ergebnis = subprocess.run(
            ["xmlcatalog", str(catalog_pfad), VALUELISTS_DTD_SYSTEM_ID],
            capture_output=True, text=True
        )
    except FileNotFoundError:
        raise RuntimeError(
            "xmlcatalog nicht gefunden. libxml2-utils installieren "
            "(apt-get install libxml2-utils)."
        )
    aufgeloest = ergebnis.stdout.strip()
    if ergebnis.returncode != 0 or not aufgeloest:
        raise RuntimeError(
            f"Catalog '{catalog_pfad}' konnte '{VALUELISTS_DTD_SYSTEM_ID}' "
            f"nicht aufloesen: {ergebnis.stderr.strip()}"
        )
    dtd_pfad = Path(aufgeloest)
    if not dtd_pfad.is_file():
        raise RuntimeError(
            f"Catalog loest '{VALUELISTS_DTD_SYSTEM_ID}' auf '{dtd_pfad}' "
            f"auf, aber diese Datei existiert nicht."
        )
    return dtd_pfad


def find_valuelists(repo_root: Path):
    p = repo_root / "metadata" / "valuelists.xml"
    return p if p.is_file() else None


def validate_dtd(xml_path: Path, dtd_path: Path):
    """xmllint --dtdvalid: prueft Struktur unabhaengig vom internen DOCTYPE.
    Rueckgabe: (valide: bool, fehlermeldungen: list[str]). Filtert
    xmllint's eigene, irrefuehrende Vorab-Warnung heraus (erscheint auch
    bei Erfolg, siehe resolve_dtd_pfad()-Docstring oben) - analog F/G."""
    try:
        result = subprocess.run(
            ["xmllint", "--noout", "--dtdvalid", str(dtd_path), str(xml_path)],
            capture_output=True, text=True,
        )
    except FileNotFoundError:
        print("FEHLER: xmllint nicht gefunden (libxml2-utils installiert?)", file=sys.stderr)
        sys.exit(2)
    if result.returncode == 0:
        return True, []
    fehlerzeilen = [
        zeile for zeile in result.stderr.splitlines()
        if any(marker in zeile for marker in ECHTE_FEHLER_MARKER)
    ]
    if not fehlerzeilen:
        fehlerzeilen = [
            f"xmllint meldet Exitcode {result.returncode} ohne auswertbare "
            f"Fehlermeldung."
        ]
    return False, fehlerzeilen


def merge_valuelists(paths):
    """Merged mehrere valuelist-set-Dateien feldweise. ERSTE Datei in der
    Liste gewinnt bei Ueberschneidung (Aufrufer uebergibt weiterhin [A, B]
    in dieser Reihenfolge - A zuerst, damit A gewinnt; Protokoll v15
    Abschnitt 4/6, korrigiert gegenueber v14, dort noch "B gewinnt"/letzte
    Datei gewinnt).

    Gibt zusaetzlich die Liste der Felder zurueck, die in mehr als einer
    Datei vorkommen (also tatsaechlich ueberschrieben wurden) - Protokoll
    v14 Abschnitt 3 (MUSS: Pruefung auf Abweichung bei Override) und
    Abschnitt 5 ("Warnung bei Abweichung A/B")."""
    fields = {}
    order = []
    feld_herkunft = {}  # field -> Anzahl Dateien, die dieses Feld definieren
    for p in paths:
        if p is None:
            continue
        tree = ET.parse(p)
        root = tree.getroot()
        for vl in root.findall("valuelist"):
            field = vl.get("field")
            if field is None:
                continue
            if field not in fields:
                order.append(field)
                fields[field] = vl  # nur beim ERSTEN Vorkommen setzen -> A gewinnt
            feld_herkunft[field] = feld_herkunft.get(field, 0) + 1
    ueberschriebene_felder = sorted(f for f, n in feld_herkunft.items() if n > 1)
    merged = ET.Element("valuelist-set")
    for field in order:
        merged.append(fields[field])
    return ET.ElementTree(merged), ueberschriebene_felder


def run_saxon(saxon_classpath, source, xsl, out):
    r = subprocess.run(
        ["java", "-cp", saxon_classpath, "net.sf.saxon.Transform",
         f"-s:{source}", f"-xsl:{xsl}", f"-o:{out}"],
        capture_output=True, text=True,
    )
    return r.returncode == 0, r.stderr.strip()


def compile_schematron(sch_path, skeleton_dir, saxon_classpath, work_dir):
    s1, s2, validator = work_dir / "s1.xsl", work_dir / "s2.xsl", work_dir / "validator.xsl"
    steps = [
        (sch_path, skeleton_dir / "iso_dsdl_include.xsl", s1),
        (s1, skeleton_dir / "iso_abstract_expand.xsl", s2),
        (s2, skeleton_dir / "iso_svrl_for_xslt2.xsl", validator),
    ]
    for src, xsl, out in steps:
        ok, err = run_saxon(saxon_classpath, src, xsl, out)
        if not ok:
            print(f"FEHLER: Schematron-Kompilierung fehlgeschlagen ({xsl.name}):\n{err}",
                  file=sys.stderr)
            sys.exit(2)
    return validator


def parse_svrl_via_subprocess(parse_svrl_py, svrl_datei, modus):
    r = subprocess.run(
        [sys.executable, str(parse_svrl_py), str(svrl_datei), modus],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        print(f"FEHLER: parse_svrl.py ({modus}) fehlgeschlagen: {r.stderr.strip()}", file=sys.stderr)
        return []
    return [line for line in r.stdout.splitlines() if line.strip()]


def find_dita_files(repo_root: Path):
    return sorted(d for d in repo_root.rglob("*.dita") if ".git" not in d.parts)


def main():
    parser = argparse.ArgumentParser(
        description="Modul E - Metadaten-Validierung gegen metadata_rules.sch")
    parser.add_argument("--input", nargs="+", required=True,
                         help="Repo-Wurzel(n): A zuerst, optional B danach (A ueberschreibt B feldweise)")
    parser.add_argument("--schema", required=True, type=Path)
    parser.add_argument("--catalog", required=True, type=Path,
                         help="Pfad zu E's catalog.xml (loest valuelists.dtd "
                              "auf, analog F/G - Protokoll v21 Abschnitt 6).")
    parser.add_argument("--saxon-classpath", required=True)
    parser.add_argument("--skeleton-dir", required=True, type=Path)
    parser.add_argument("--parse-svrl", required=True, type=Path)
    args = parser.parse_args()

    repos = [Path(p).resolve() for p in args.input]
    for r in repos:
        if not r.is_dir():
            print(f"FEHLER: Repo-Pfad nicht gefunden: {r}", file=sys.stderr)
            sys.exit(2)

    try:
        dtd_pfad = resolve_dtd_pfad(args.catalog)
    except RuntimeError as e:
        print(f"FEHLER: {e}", file=sys.stderr)
        sys.exit(2)

    # --- Schritt 1: valuelists.xml je Repo finden + DTD-pruefen ---
    valuelists_paths = []
    fehler = 0
    for i, repo in enumerate(repos):
        vl = find_valuelists(repo)
        if vl is None:
            if i == 0:
                print(f"WARNUNG: metadata/valuelists.xml fehlt in {repo} (Modul E ist "
                      f"eingebunden, aber die Datei ist nicht vorhanden). "
                      f"Metadaten-Pruefung wird uebersprungen.")
                print("Hinweis: Ohne Werteliste wuerde jede Wert-Regel faelschlich "
                      "als Verstoss gemeldet - siehe modul_e_struktur.md.")
                sys.exit(0)
            else:
                print(f"WARNUNG: metadata/valuelists.xml fehlt in {repo} (optionaler "
                      f"Override durch B) - wird uebersprungen.")
            continue
        ok, fehlerzeilen = validate_dtd(vl, dtd_pfad)
        if not ok:
            print(f"FEHLER: {vl} verletzt valuelists.dtd:", file=sys.stderr)
            for zeile in fehlerzeilen:
                print(f"  -> {zeile}", file=sys.stderr)
            fehler += 1
        valuelists_paths.append(vl)

    if fehler:
        sys.exit(1)

    with tempfile.TemporaryDirectory() as tmp:
        work_dir = Path(tmp)

        # --- Schritt 2: feldweise mergen -> merged/valuelists.xml ---
        merged_dir = work_dir / "merged"
        merged_dir.mkdir()
        merged_tree, ueberschriebene_felder = merge_valuelists(valuelists_paths)
        merged_root = merged_tree.getroot()

        # Abweichungspruefung bei Override (Protokoll v14 Abschnitt 3, MUSS
        # + Abschnitt 5: "Warnung bei Abweichung A/B"). Nur relevant, wenn
        # tatsaechlich mehr als ein Repo angegeben wurde.
        if len(valuelists_paths) > 1 and ueberschriebene_felder:
            print("WARNUNG: folgende Felder sind in mehr als einer "
                  "valuelists.xml definiert - A gewinnt, B's Wert wird fuer "
                  f"diese Felder verworfen (Abschnitt 6): {', '.join(ueberschriebene_felder)}")

        # Stub-Konvention (Protokoll Abschnitt 6): <valuelist-set> mit TODO-
        # Kommentar, aber ohne <valuelist>-Kinder ist DTD-gueltig und daher
        # von find_valuelists() ununterscheidbar von einer "echten" Datei.
        # Ohne diese Pruefung wuerde jede Wert-Regel gegen eine leere Liste
        # laufen und faelschlich fuer JEDE Topic-Datei fehlschlagen (Fund
        # aus dem Pruefchat, empirisch bestaetigt). Wie "fehlt" behandeln:
        # Warnung statt Abbruch, Schematron-Lauf ueberspringen.
        if len(merged_root.findall("valuelist")) == 0:
            print("WARNUNG: metadata/valuelists.xml enthaelt (nach Merge) "
                  "keine <valuelist>-Elemente - vermutlich noch im Stub-Zustand "
                  "(Protokoll Abschnitt 6). Metadaten-Pruefung wird uebersprungen.")
            print("Hinweis: Ohne Werteliste wuerde jede Wert-Regel faelschlich "
                  "als Verstoss gemeldet - siehe modul_e_struktur.md.")
            sys.exit(0)

        merged_path = merged_dir / "valuelists.xml"
        merged_tree.write(merged_path, encoding="UTF-8", xml_declaration=True)

        # --- Schritt 3: Schematron kompilieren ---
        validator = compile_schematron(args.schema, args.skeleton_dir,
                                        args.saxon_classpath, work_dir)

        # --- Schritt 4: jede .dita-Datei pruefen ---
        gesamt_fehler = []
        gesamt_warnungen = []
        geprueft = 0
        for repo in repos:
            for dita_datei in find_dita_files(repo):
                geprueft += 1
                svrl_out = work_dir / "result.svrl"
                ok, err = run_saxon(args.saxon_classpath, dita_datei, validator, svrl_out)
                if not ok:
                    print(f"FEHLER: Saxon-Aufruf fuer {dita_datei} fehlgeschlagen:\n{err}",
                          file=sys.stderr)
                    gesamt_fehler.append(f"{dita_datei}: Saxon-Aufruf fehlgeschlagen")
                    continue
                for text in parse_svrl_via_subprocess(args.parse_svrl, svrl_out, "fehler"):
                    gesamt_fehler.append(f"{dita_datei}: {text}")
                for text in parse_svrl_via_subprocess(args.parse_svrl, svrl_out, "warnungen"):
                    gesamt_warnungen.append(f"{dita_datei}: {text}")

    print(f"{geprueft} .dita-Datei(en) geprueft.")
    if gesamt_warnungen:
        print(f"\n{len(gesamt_warnungen)} Warnung(en):")
        for w in gesamt_warnungen:
            print(f"  - {w}")
    if gesamt_fehler:
        print(f"\n{len(gesamt_fehler)} Fehler:")
        for f in gesamt_fehler:
            print(f"  - {f}")
        sys.exit(1)

    print("Keine Fehler gefunden.")
    sys.exit(0)


if __name__ == "__main__":
    main()
