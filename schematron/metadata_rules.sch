<?xml version="1.0" encoding="UTF-8"?>
<!--
  metadata_rules.sch (Modul E, metadata_validation)
  DITA-Modularisierung v14, Abschnitt 7 (Modul E) + Abschnitt 5.

  Voraussetzung: valuelists_merged.xml (Merge A+B, B gewinnt) liegt unter
  merged/valuelists.xml relativ zu der aus dieser Datei kompilierten
  validator.xsl (siehe modul_e_struktur.md, Design-Entscheidung
  "Merge-Pfad-Konvention"). document() referenziert diesen Pfad daher als
  literale Zeichenkette, nicht als xsl:param (funktioniert nicht mit dem
  Standard-ISO-Schematron-Skeleton, siehe modul_e_struktur.md).

  ACHTUNG Regel 10 (translation-status/Ausgangsmodul-Pruefung): Die
  Ableitung des Ausgangsmodul-Pfads aus dem Uebersetzungspfad
  (.../translations/[lang]/... -> .../docs/...) basiert auf der v8-
  Vorgaenger-Konvention. Modul L (content_translation), das diese
  Struktur verbindlich festlegt, existiert noch nicht - siehe
  OPEN_ISSUES.md.
-->
<schema xmlns="http://purl.oclc.org/dsdl/schematron" queryBinding="xslt2">

  <title>Modul E - Metadaten-Validierung (Struktur + Inhalt gegen valuelists.xml)</title>

  <!-- ===================================================================
       Pattern 1: Pflichtfelder (Struktur) - Regeln 1, 5, 7
       =================================================================== -->
  <pattern id="pflichtfelder">
    <rule context="metadata">
      <assert test="audience" id="regel1">
        Regel 1: &lt;audience&gt;-Element fehlt in prolog/metadata.
      </assert>
      <assert test="othermeta[@name='lifecycle-stage']" id="regel5">
        Regel 5: &lt;othermeta name="lifecycle-stage"&gt; fehlt in prolog/metadata.
      </assert>
      <assert test="contains(base-uri(), '/translations/') or othermeta[@name='status']" id="regel7">
        Regel 7: &lt;othermeta name="status"&gt; fehlt in prolog/metadata (gilt nur außerhalb translations/[lang]/, dort tritt translation-status an die Stelle von status).
      </assert>
    </rule>
  </pattern>

  <!-- ===================================================================
       Pattern 2: audience-Werte - Regeln 2, 3, 4
       =================================================================== -->
  <pattern id="audience-werte">
    <rule context="audience">
      <let name="vl" value="document('merged/valuelists.xml')"/>
      <assert test="@type and $vl//valuelist[@field='audience-type']//value[@name=current()/@type]" id="regel2">
        Regel 2: audience/@type '<value-of select="@type"/>' nicht in Werteliste 'audience-type'.
      </assert>
      <assert test="@job and $vl//valuelist[@field='audience-job']//value[@name=current()/@job]" id="regel3">
        Regel 3: audience/@job '<value-of select="@job"/>' nicht in Werteliste 'audience-job'.
      </assert>
      <assert test="@experiencelevel and $vl//valuelist[@field='audience-experiencelevel']//value[@name=current()/@experiencelevel]" id="regel4">
        Regel 4: audience/@experiencelevel '<value-of select="@experiencelevel"/>' nicht in Werteliste 'audience-experiencelevel'.
      </assert>
    </rule>
  </pattern>

  <!-- ===================================================================
       Pattern 3: lifecycle-stage-Werte (Mehrfachwerte) - Regel 6
       =================================================================== -->
  <pattern id="lifecycle-stage-werte">
    <rule context="othermeta[@name='lifecycle-stage']">
      <let name="vl" value="document('merged/valuelists.xml')"/>
      <assert test="normalize-space(@content) != ''
                     and (every $w in tokenize(normalize-space(@content), '\s+')
                          satisfies $vl//valuelist[@field='lifecycle-stage']//value[@name=$w])" id="regel6">
        Regel 6: lifecycle-stage-Wert(e) '<value-of select="@content"/>' enthalten einen nicht in der Werteliste 'lifecycle-stage' vorhandenen Wert.
      </assert>
    </rule>
  </pattern>

  <!-- ===================================================================
       Pattern 4: status-Werte - Regel 8
       =================================================================== -->
  <pattern id="status-werte">
    <rule context="othermeta[@name='status']">
      <let name="vl" value="document('merged/valuelists.xml')"/>
      <assert test="@content and $vl//valuelist[@field='status']//value[@name=current()/@content]" id="regel8">
        Regel 8: status-Wert '<value-of select="@content"/>' nicht in Werteliste 'status'.
      </assert>
    </rule>
  </pattern>

  <!-- ===================================================================
       Pattern 5: translation-status (Pfad, Cross-File, Werte) - Regeln 9, 10, 11
       =================================================================== -->
  <pattern id="translation-status">
    <rule context="othermeta[@name='translation-status']">
      <let name="vl" value="document('merged/valuelists.xml')"/>
      <let name="quelldatei" value="replace(base-uri(), 'translations/[^/]+/', 'docs/')"/>

      <assert test="contains(base-uri(), '/translations/')" id="regel9">
        Regel 9: translation-status darf nur in translations/[lang]/ stehen (aktueller Pfad: <value-of select="base-uri()"/>).
      </assert>

      <assert test="not(contains(base-uri(), '/translations/'))
                     or (doc-available($quelldatei)
                         and document($quelldatei)//othermeta[@name='status'][@content='approved'])" id="regel10">
        Regel 10: translation-status nur erlaubt, wenn Ausgangsmodul (<value-of select="$quelldatei"/>) status=approved hat. ACHTUNG: Pfad-Ableitung basiert auf v8-Konvention, Modul L legt dies noch nicht verbindlich fest (siehe OPEN_ISSUES.md).
      </assert>

      <assert test="@content and $vl//valuelist[@field='translation-status']//value[@name=current()/@content]" id="regel11">
        Regel 11: translation-status-Wert '<value-of select="@content"/>' nicht in Werteliste 'translation-status'.
      </assert>
    </rule>
  </pattern>

  <!-- ===================================================================
       Pattern 6: prodname-Werte (mehrere prodinfo-Bloecke, je einzeln) - Regel 12
       =================================================================== -->
  <pattern id="prodname-werte">
    <rule context="prodname">
      <let name="vl" value="document('merged/valuelists.xml')"/>
      <assert test="normalize-space(.) != '' and $vl//valuelist[@field='prodname']//value[@name=normalize-space(current())]" id="regel12">
        Regel 12: prodname-Wert '<value-of select="."/>' nicht in Werteliste 'prodname'.
      </assert>
    </rule>
  </pattern>

  <!-- ===================================================================
       Pattern 7: @product-Attribut (an beliebigem Element) - Regel 13
       =================================================================== -->
  <pattern id="product-attribut">
    <rule context="*[@product]">
      <let name="vl" value="document('merged/valuelists.xml')"/>
      <assert test="$vl//valuelist[@field='product']//value[@name=current()/@product]" id="regel13">
        Regel 13: @product-Wert '<value-of select="@product"/>' nicht in Werteliste 'product'.
      </assert>
    </rule>
  </pattern>

</schema>
