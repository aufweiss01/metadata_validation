<?xml version="1.0" encoding="UTF-8"?>
<!--
  metadata_rules.sch - module E (metadata_validation)

  Checks the metadata of DITA topics (structure and values) according to
  the metadata model (configuration protocol, section 7 A, tickets
  DITA-019 and DITA-056).

  Allowed values are not part of this file. validate_metadata.py merges
  metadata/valuelists.xml of A and B field by field (A wins) and writes
  the result to merged/valuelists.xml next to the validator compiled from
  this file; $vl reads it from there.

  Parameters: a <let> directly under <schema> becomes a stylesheet
  parameter. validate_metadata.py sets them per topic, because they
  depend on the folder of the topic, never on its file name:
    shared-topic    true() = topic belongs to B (shared_content)
    fragment-topic  true() = topic lies in a folder fr.* (collection of
                    reusable fragments)

  Rule numbers are permanent. Rules 5 and 6 (lifecycle-stage) were
  dropped with v2.0.0 and are not assigned again.
-->
<schema xmlns="http://purl.oclc.org/dsdl/schematron" queryBinding="xslt2">

  <title>Module E - metadata validation</title>

  <let name="shared-topic" value="false()"/>
  <let name="fragment-topic" value="false()"/>
  <let name="vl" value="document('merged/valuelists.xml')"/>

  <!-- ===================================================================
       Mandatory metadata of every topic - rules 1, 7, 15
       The context is the topic element itself (not <metadata>), so that a
       topic without <prolog> or <metadata> is reported as well.
       =================================================================== -->
  <pattern id="mandatory">
    <rule context="/*[not(self::dita or self::map or self::bookmap)] | /dita/*">
      <let name="no-audience-needed"
           value="$fragment-topic
                  or tokenize(normalize-space(@outputclass), ' ') = ('titlepage', 'imprint')"/>
      <assert test="prolog/metadata/audience or $no-audience-needed" id="rule1">
        Rule 1: &lt;audience&gt; is missing in prolog/metadata.
      </assert>
      <assert test="contains(base-uri(), '/translations/') or prolog/metadata/othermeta[@name='status']" id="rule7">
        Rule 7: &lt;othermeta name="status"&gt; is missing in prolog/metadata.
      </assert>
      <assert test="@product or $shared-topic" id="rule15">
        Rule 15: the attribute @product is missing on the root element (product or variant from the value list 'product').
      </assert>
    </rule>
  </pattern>

  <!-- ===================================================================
       audience: one role and one activity per element - rules 2, 3, 4
       =================================================================== -->
  <pattern id="audience-values">
    <rule context="audience">
      <assert test="$vl//valuelist[@field='audience-type']//value[@name=current()/@type]" id="rule2">
        Rule 2: audience/@type '<value-of select="@type"/>' is not in the value list 'audience-type'.
      </assert>
      <assert test="$vl//valuelist[@field='audience-job']//value[@name=current()/@job]" id="rule3">
        Rule 3: audience/@job '<value-of select="@job"/>' is not in the value list 'audience-job'.
      </assert>
      <assert test="not(@experiencelevel) or $vl//valuelist[@field='audience-experiencelevel']//value[@name=current()/@experiencelevel]" id="rule4">
        Rule 4: audience/@experiencelevel '<value-of select="@experiencelevel"/>' is not in the value list 'audience-experiencelevel' (optional attribute, remove it if not needed).
      </assert>
    </rule>
  </pattern>

  <!-- ===================================================================
       status - rule 8
       =================================================================== -->
  <pattern id="status-values">
    <rule context="othermeta[@name='status']">
      <assert test="$vl//valuelist[@field='status']//value[@name=current()/@content]" id="rule8">
        Rule 8: status '<value-of select="@content"/>' is not in the value list 'status'.
      </assert>
    </rule>
  </pattern>

  <!-- ===================================================================
       translation-status (path, source topic, value) - rules 9, 10, 11
       The path of the source topic (translations/[lang]/ replaced by
       docs/) is a convention of the predecessor project; module L
       (content_translation, DITA-044) will define it.
       =================================================================== -->
  <pattern id="translation-status">
    <rule context="othermeta[@name='translation-status']">
      <let name="source-topic" value="replace(base-uri(), 'translations/[^/]+/', 'docs/')"/>
      <assert test="contains(base-uri(), '/translations/')" id="rule9">
        Rule 9: translation-status is only allowed in translations/[lang]/ (current path: <value-of select="base-uri()"/>).
      </assert>
      <assert test="not(contains(base-uri(), '/translations/'))
                     or (doc-available($source-topic)
                         and document($source-topic)//othermeta[@name='status'][@content='approved'])" id="rule10">
        Rule 10: translation-status is only allowed if the source topic (<value-of select="$source-topic"/>) has the status 'approved'.
      </assert>
      <assert test="$vl//valuelist[@field='translation-status']//value[@name=current()/@content]" id="rule11">
        Rule 11: translation-status '<value-of select="@content"/>' is not in the value list 'translation-status'.
      </assert>
    </rule>
  </pattern>

  <!-- ===================================================================
       prodinfo is forbidden - rule 12
       =================================================================== -->
  <pattern id="prodinfo-forbidden">
    <rule context="prodinfo">
      <assert test="false()" id="rule12">
        Rule 12: &lt;prodinfo&gt; is not allowed. Enter product and variant in the attribute @product on the root element.
      </assert>
    </rule>
  </pattern>

  <!-- ===================================================================
       @product on any element, every single value - rule 13
       =================================================================== -->
  <pattern id="product-values">
    <rule context="*[@product]">
      <let name="unknown"
           value="for $w in tokenize(normalize-space(@product), ' ')
                  return if ($vl//valuelist[@field='product']//value[@name=$w]) then () else $w"/>
      <assert test="normalize-space(@product) != '' and empty($unknown)" id="rule13">
        Rule 13: @product '<value-of select="@product"/>' on &lt;<value-of select="name()"/>&gt; is empty or contains a value that is not in the value list 'product'.
      </assert>
    </rule>
  </pattern>

  <!-- ===================================================================
       component: optional, empty allowed - rule 14
       =================================================================== -->
  <pattern id="component-values">
    <rule context="othermeta[@name='component']">
      <assert test="normalize-space(@content) = ''
                     or $vl//valuelist[@field='component']//value[@name=normalize-space(current()/@content)]" id="rule14">
        Rule 14: component '<value-of select="@content"/>' is not in the value list 'component' (the value may stay empty).
      </assert>
    </rule>
  </pattern>

</schema>
