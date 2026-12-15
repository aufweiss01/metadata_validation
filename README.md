# metadata_validation

Module E of the modular DITA document management (configuration protocol,
section 7 E). Checks the metadata of DITA topics (`*.dita`) in A (with B)
or in B alone against `schematron/metadata_rules.sch`. The allowed values
come from `metadata/valuelists.xml` of A and B; this file is checked as
well. Customer-neutral, exists once, optional per repository
(`vars.USE_MODULE_E`).

## What this repository is responsible for - and what not

- **Responsible:** mandatory metadata in the prolog and on the root
  element, comparison with the value lists, merging the value lists of A
  and B, structure and values of `metadata/valuelists.xml`.
- **Not responsible:** validity of topics against the DITA DTD (module C),
  links (module D), terminology (module F), naming (module Q), PDF/HTML
  publication (modules G/H). Maps are not checked.

## Structure

```
metadata_validation/
├── README.md                            <- this file
├── .gitignore
├── .github/actions/validate/
│   ├── action.yml                       <- composite action, called by A/B
│   ├── validate_metadata.py             <- value lists, topic search, call of Saxon, output
│   └── parse_svrl.py                    <- reads the Schematron result
├── schematron/
│   ├── metadata_rules.sch               <- the rules
│   ├── valuelists.dtd                   <- structure of metadata/valuelists.xml
│   └── catalog.xml                      <- resolves the name "valuelists.dtd" to the file above
└── tests/
    └── test_validate_metadata.py        <- unit tests
```

## Call from A or B

```yaml
# A (shared-path and exclude only if B is included, otherwise empty)
- uses: <org>/metadata_validation/.github/actions/validate@v2.0.0
  with:
    project-path: .
    shared-path: contents/shared
    exclude: contents/shared/templates

# B alone
- uses: <org>/metadata_validation/.github/actions/validate@v2.0.0
  with:
    project-path: ''
    shared-path: .
    exclude: templates
```

| Input | Required | Meaning |
|---|---|---|
| `project-path` | no (default `.`) | Root folder of A. Empty in the pipeline of B. |
| `shared-path` | no | Root folder of B. Every topic below this folder counts as a topic of B, whatever its file name. Empty = A alone. If both paths name the same folder, this counts as "B alone". |
| `exclude` | no | Folders to skip, separated by spaces. The topic templates of B contain placeholders on purpose and must be excluded. A folder that does not exist is only a note. |

The version (`@v2.0.0`) is entered explicitly by the calling pipeline (A
**and** B) and never updated automatically (protocol section 6).

## Rules

Every violation blocks (exit code 1).

| Rule | Checked |
|---|---|
| 1 | `<audience>` present in `prolog/metadata` (exceptions below) |
| 2, 3 | each `<audience>`: `@type` from the list `audience-type`, `@job` from `audience-job`, one value each |
| 4 | `<audience>`: `@experiencelevel`, only if set, from `audience-experiencelevel` |
| 7, 8 | `<othermeta name="status">` present (not in `translations/`), value from `status` |
| 9 - 11 | `<othermeta name="translation-status">` only in `translations/[lang]/`, source topic approved, value from `translation-status` (convention of the predecessor project until module L exists) |
| 12 | `<prodinfo>` is forbidden |
| 13 | every single value in `@product`, on any element, from the list `product`; not empty |
| 14 | `<othermeta name="component">` empty or a value from `component` |
| 15 | `@product` on the root element: mandatory in A, optional in B |

Rules 5 and 6 (`lifecycle-stage`) no longer exist.

- **No `<audience>` needed (rule 1):** topics with
  `outputclass="titlepage"` or `outputclass="imprint"` on the root element
  and topics in a folder `fr.*` (collections of reusable fragments). If
  they contain `<audience>`, its values are checked.
- **Empty values and placeholders** such as `[PRODUCT]` are reported like
  wrong values. A topic created from a template is red until it is filled
  in (intended).

## Value lists

- **Structure** against `valuelists.dtd`. If it is wrong, the topics are
  not checked.
- **Values:** only lowercase letters (a-z), digits, `.`, `_` and `-`; no
  spaces (a space separates several values in one attribute), not empty.
  The message names file, field and value. Recommendation, not checked:
  use `.` only between a parent and a more specific value (`x200.xl`).
- **"A wins" field by field:** if A and B both define a field, the list of
  A replaces the list of B completely (`[WARNING]` in the log). Maintain
  customer-wide lists (`audience-type`, `audience-job`, `product`,
  `status`) only in B; A defines them only without B.
- **File missing** in A or B: warning, the lists of the other repository
  apply. No list at all, or no `<valuelist>` in it: warning, topics are
  not checked.

## Practical notes

- **The DITA DTD is not loaded.** A topic names its DTD in the DOCTYPE
  line; this module tells the XML parser not to load it. The rules need
  nothing from the DTD, and module C checks the validity.
- **Tools:** Saxon-HE 12.9 and xmlresolver 5.2.2 (Maven Central), ISO
  Schematron skeleton (pinned to commit `77dcd36c`, it has no release
  tags), Java 21. They are cached directly after the download. `xmllint`
  and `xmlcatalog` (package `libxml2-utils`) are installed if missing.
- **Running time:** Saxon starts once per topic, several topics at the
  same time (at most four). Measured with two processor cores: about 0.6
  seconds per topic.
- **Findings** are listed in the log and shown as annotations in the pull
  request.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | no blocking finding (warnings possible) |
| 1 | at least one blocking finding |
| 2 | wrong call, missing tool or unexpected crash (`::error::` in the log) - an incomplete run never passes as "OK" |

## Version history

| Version | Changes |
|---|---|
| `v2.0.0` | Rules follow the metadata model: `lifecycle-stage` dropped, `prodinfo` forbidden, `@product` mandatory in A with every value checked, `component` checked, `@experiencelevel` optional. Topics with a DOCTYPE line can be read. Topics without `<prolog>` are reported. Topics of B are recognised by their folder and checked only once. Values in `valuelists.xml` checked. Lists of B apply if the file is missing in A. Input `exclude`; inputs `pfad-a`/`pfad-b` renamed to `project-path`/`shared-path`; all texts in English; unit tests; tools cached directly after the download; no `OPEN_ISSUES.md` (open points as tickets). |
| `v1.0.0` | First version. Could not read topics with a DOCTYPE line. |

## Running the checks locally

Unit tests (from the folder `metadata_validation`):

```
python -m unittest discover -s tests -v
```

Without further tools, the tests that need `xmllint` or Saxon are skipped
(`OK (skipped=23)` of 43 tests). For the complete run, install Java 21 and
`libxml2-utils`, put the three jar files and the four skeleton files (see
the download step in `action.yml`) into a folder and set the environment
variables `E_SAXON_CLASSPATH` and `E_SKELETON_DIR`.
