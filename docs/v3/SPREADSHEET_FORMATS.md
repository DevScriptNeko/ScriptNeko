# Spreadsheets in the format editor

## Implementation scope

Shared Format API 1 adapters handle XLSX/XLS/ODS reads, stable unit identity, explicit sheet selection and edits in the original format. Binary samples, sheet inspection/paginated rows, recipe validation, project sources and wizard ZIP discovery use the same pipeline. The Neko editor places source options/data on the left and column mapping/dialogue preview on the right, with light/dark, laptop and mobile-pane layouts. Acceptance covers roundtrip with formulas/unrelated data, limits, API/ACL/CAS/retry, project import/edit/export and UI; live inspection must not change existing projects.

## One document mechanism

`xlsx`, `xls`, `ods` are adapters in the registry used by document import, dialogue editing, speaker discovery, AI translation and export. CSV retains `csv`. There is no separate spreadsheet translation store/export pipeline. Recipes select an exact sheet/columns; changing sheet requires mapping review.

| Field | Meaning |
| --- | --- |
| `sheet_name` | Exact single sheet name, required by parser. |
| `has_header` | Whether a header row exists. |
| `header_row` | Physical 1-based header row; default 1. |
| `start_row` | Physical 1-based first data row; default after header, or 1 without header. |
| `id_mode` | column for stable IDs, explicit row for positional IDs. |
| `id_column` / `text_column` | Zero-based indices; text required, ID required in column mode. |
| `speaker_column` / `gender_column` | Index or null; gender_column must be explicit. |
| `target_column` | Separate translation column; omission writes source-text column. |
| `gender_map` | Optional mapping from source gender values. |

Registry gender is M/F/unknown. m/male/f/female are case-insensitive; known gender reaches AI even without a separate character record. Row range 1–100,000(XLS1–65,536); columns 0–16,383(XLS0–255).

CSV retains delimiter/encoding/has_header/id_mode and the same column indices. Binary workbooks reject encoding. Missing translation and deliberately empty text remain distinct. Duplicate IDs fail rather than silently merging dialogues.

## Samples and API

One `sample_content` contract is discriminated by template_type: literal text for text formats, canonical base 64 raw bytes for xlsx/xls/ods, without a data-URL prefix. No parallel sample field or identity-changing recipe/import/job migration was introduced.

- `POST /api/v1/recipes/samples/decode?template_type=xlsx`: application/octet-stream bytes; returns base 64 content, encoding:null, size and exact SHA-256. Text uses encoding instead.
- `POST /api/v1/recipes/samples/inspect`: sample_content,template_type,config,offset,limit(default 10,max 20); returns actual sheets, column indices/letters/headers, physical row numbers and paged cells without complete dialogue mapping.
- `POST /api/v1/recipes/preview`: validates the whole document, returns at most five units. Workbooks add sample_spreadsheet,target,target_field; CSV retains sample_csv.
- Binary project-source reads return identical bytes in base 64. Recipe saves retain the sample in the existing CAS store.

Recipe authoring requires current administrator, session, CSRF and allowed origin, rechecked after work. Decode/inspect create no projects/documents/recipes. Samples are limited to 8 MiB raw, preview responses 2 MiB, inspection 256 columns; parser/export have document limits. ZIP/XML is read without extraction and with resource bounds.

## File preservation

No-op export returns identical bytes. XLSX/ODS update only target cells in the relevant ZIP/XML part and preserve other archive parts. XLS uses BIFF8(Excel 97–2003), with no format conversion and unrelated streams retained. Formulas/macros/external links never execute. Targets are text even when beginning with equals. Formula cells or unsupported merged-cell targets fail instead of destroying content. Older/encrypted XLS needs a supported copy.

Historical acceptance/screenshots: `.artifacts/spreadsheet-20261010/`.
