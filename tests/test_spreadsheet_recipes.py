"""Spreadsheet authoring, import and export through public APIs on disposable data.

The documents below are synthetic. No provider, VNDB or live installation is used.
"""

from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import csv
from unittest.mock import patch
from uuid import uuid4
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

import test_plugin_app as fixture
from scriptneko.adapters.recipe_store import RecipeStore


FORMATS = ("xlsx", "xls", "csv", "ods")
HEADERS = ["ID", "Source", "Speaker", "Gender", "Translation"]
ROWS = [
    ["one", "Hello <friend> & welcome", "Alice", "F", ""],
    ["two", "Second source", "Bob", "M", "Existing translation"],
    ["three", "Third source", "Alice", "F", ""],
    ["four", "Fourth source", "Bob", "M", ""],
    ["five", "Fifth source", "Alice", "F", ""],
]


def workbook(kind, rows=None):
    """Small independently constructed spreadsheet, with a second untouched sheet."""
    rows = [HEADERS] + (ROWS if rows is None else rows)
    if kind == "csv":
        import io
        stream = io.StringIO(newline="")
        csv.writer(stream).writerows(rows)
        return stream.getvalue().encode("utf-8")
    output = BytesIO()
    if kind == "xls":
        import xlwt
        book = xlwt.Workbook()
        for name, values in (("Dialogues", rows), ("Reference", [["Unchanged", "Reference data"]])):
            sheet = book.add_sheet(name)
            for row_index, row in enumerate(values):
                for column, value in enumerate(row):
                    sheet.write(row_index, column, value)
        book.save(output)
        return output.getvalue()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        if kind == "xlsx":
            archive.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
            archive.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
            archive.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Dialogues" sheetId="1" r:id="rId1"/><sheet name="Reference" sheetId="2" r:id="rId2"/></sheets></workbook>')
            archive.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/></Relationships>')
            for index, values in enumerate((rows, [["Unchanged", "Reference data"]]), 1):
                content = "".join('<row r="' + str(row_index) + '">' + "".join('<c r="' + chr(65 + column) + str(row_index) + '" t="inlineStr"><is><t xml:space="preserve">' + escape(str(value)) + '</t></is></c>' for column, value in enumerate(row)) + '</row>' for row_index, row in enumerate(values, 1))
                archive.writestr(f"xl/worksheets/sheet{index}.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + content + '</sheetData></worksheet>')
        elif kind == "ods":
            archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet", compress_type=ZIP_STORED)
            archive.writestr("META-INF/manifest.xml", '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2"><manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/><manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>')
            sheets = "".join('<table:table table:name="' + name + '">' + "".join('<table:table-row>' + "".join('<table:table-cell office:value-type="string"><text:p>' + escape(str(value)) + '</text:p></table:table-cell>' for value in row) + '</table:table-row>' for row in values) + '</table:table>' for name, values in (("Dialogues", rows), ("Reference", [["Unchanged", "Reference data"]])))
            archive.writestr("content.xml", '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2"><office:body><office:spreadsheet>' + sheets + '</office:spreadsheet></office:body></office:document-content>')
        else:
            raise ValueError("Unsupported synthetic spreadsheet")
    return output.getvalue()


def recipe(kind, *, name=None):
    config = dict(id_mode="column", id_column=0, text_column=1, speaker_column=2,
                  gender_column=3, target_column=4, has_header=True, gender_map={"F": "F", "M": "M"})
    if kind == "csv":
        config.update(delimiter=",", encoding="utf-8")
    else:
        config.update(sheet_name="Dialogues", header_row=1, start_row=2)
    raw = workbook(kind)
    return dict(schema_version=2, name=name or "Spreadsheet " + kind,
                template_type=kind, file_extension="." + kind, config=config,
                sample_content=raw.decode("utf-8") if kind == "csv" else b64encode(raw).decode("ascii"))


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        fixture.data().grant(2, "Fixture", 1)
        self.project = fixture.project_id()

    def save(self, value, revision=None, operation_id=None, client=None):
        return (client or self.admin).post("/api/v1/recipes", json=dict(
            operation_id=operation_id or uuid4().hex, revision=revision, recipe=value))

    def get(self, name):
        return self.admin.get("/api/v1/recipes/item", query_string={"name": name})

    def decode(self, kind, raw=None, client=None, **options):
        return (client or self.admin).post("/api/v1/recipes/samples/decode",
            query_string={} if kind == "csv" else {"template_type": kind}, data=workbook(kind) if raw is None else raw,
            content_type="application/octet-stream", **options)

    def inspect(self, value, *, client=None, **options):
        return (client or self.admin).post("/api/v1/recipes/samples/inspect", json=dict(
            sample_content=value["sample_content"], template_type=value["template_type"],
            config=value["config"], offset=0, limit=10) | options)

    def test_project_and_uploaded_sample_preserve_the_same_exact_bytes_without_import(self):
        for kind in FORMATS:
            with self.subTest(kind=kind):
                raw = workbook(kind)
                key = "sample." + kind
                (self.runtime.paths.projects / "Fixture" / key).write_bytes(raw)
                uploaded = self.decode(kind, raw)
                self.assertEqual(uploaded.status_code, 200, uploaded.json)
                selected = self.admin.get(f"/api/v1/projects/{self.project}/recipe-sources/content",
                    query_string={"source_key": key})
                self.assertEqual(selected.status_code, 200, selected.json)
                self.assertEqual(uploaded.json, {key: value for key, value in selected.json.items()
                    if key not in {"project_id", "source_key"}})
                self.assertEqual(uploaded.json["content"], raw.decode("utf-8") if kind == "csv" else b64encode(raw).decode("ascii"))
                self.assertEqual(uploaded.json["size"], len(raw))
                self.assertEqual(uploaded.json["sha256"], sha256(raw).hexdigest())
                self.assertEqual(uploaded.json["encoding"], "utf-8" if kind == "csv" else None)
                self.assertIn(key, self.admin.get(f"/api/v1/projects/{self.project}/recipe-sources").json["files"])
        self.assertEqual(self.runtime.editing.entries(self.project), [])

    def test_sheet_inspection_is_read_only_paginated_and_keeps_physical_row_numbers(self):
        for kind in FORMATS:
            with self.subTest(kind=kind):
                value = recipe(kind)
                result = self.inspect(value, offset=1, limit=2)
                self.assertEqual(result.status_code, 200, result.json)
                data = result.json
                self.assertEqual([row["row_number"] for row in data["rows"]], [3, 4])
                self.assertEqual([row["cells"][0] for row in data["rows"]], ["two", "three"])
                self.assertEqual(data["total_rows"], 5)
                self.assertEqual(data["offset"], 1)
                self.assertEqual(data["limit"], 2)
                self.assertEqual([column["index"] for column in data["columns"]], list(range(5)))
                self.assertEqual(data["columns"][1]["label"], "Source")
                if kind != "csv":
                    self.assertEqual([sheet["name"] for sheet in data["sheets"]], ["Dialogues", "Reference"])
                    reference = self.inspect(value | {"config": value["config"] | {
                        "sheet_name": "Reference", "has_header": False, "start_row": 1}})
                    self.assertEqual(reference.status_code, 200, reference.json)
                    self.assertEqual(reference.json["rows"][0]["cells"][0], "Unchanged")
                    missing = self.inspect(value | {"config": value["config"] | {"sheet_name": "Missing"}})
                    self.assertEqual(missing.status_code, 400)
        self.assertEqual(self.runtime.editing.entries(self.project), [])

    def test_binary_samples_survive_conditional_save_restart_and_identical_retry(self):
        for kind in FORMATS:
            with self.subTest(kind=kind):
                value = recipe(kind)
                preview = self.admin.post("/api/v1/recipes/preview", json=value)
                self.assertEqual(preview.status_code, 200, preview.json)
                self.assertEqual(preview.json["total"], 5)
                self.assertEqual(preview.json["units"][0]["source"], ROWS[0][1])
                token = uuid4().hex
                result = self.save(value, operation_id=token)
                self.assertEqual(result.status_code, 200, result.json)
                self.runtime.recipes.store = RecipeStore(self.runtime.paths.templates, self.runtime.templates.registry)
                self.assertEqual(self.save(value, operation_id=token).json, result.json)
                fetched = self.get(value["name"])
                self.assertEqual(fetched.json["template"]["sample_content"], value["sample_content"])
                update = dict(value, description="Updated description")
                update.pop("sample_content")
                changed = self.save(update, revision=result.json["revision"])
                self.assertEqual(changed.status_code, 200, changed.json)
                self.assertEqual(self.get(value["name"]).json["template"]["sample_content"], value["sample_content"])
                self.assertEqual(self.save(value, revision=result.json["revision"]).status_code, 409)
                listing = self.admin.get("/api/v1/recipes").json["templates"]
                self.assertNotIn("sample_content", next(item for item in listing if item["name"] == value["name"]))

    def test_authoring_requires_current_admin_csrf_and_same_origin(self):
        value = recipe("xlsx")
        for client, status in ((self.member, 403), (self.guest, 401)):
            self.assertEqual(self.decode("xlsx", client=client).status_code, status)
            self.assertEqual(self.inspect(value, client=client).status_code, status)
            self.assertEqual(client.post("/api/v1/recipes/preview", json=value).status_code, status)
            self.assertEqual(self.save(value, client=client).status_code, status)
        for headers in ({"X-CSRF-Token": ""}, {"Origin": "https://foreign.invalid"}):
            self.assertEqual(self.decode("xlsx", headers=headers).status_code, 403)
            self.assertEqual(self.admin.post("/api/v1/recipes/samples/inspect", json=dict(
                template_type="xlsx", sample_content=value["sample_content"], config=value["config"]),
                headers=headers).status_code, 403)

    def test_binary_content_rejects_invalid_base64_corrupt_workbooks_and_wrong_format(self):
        for kind in ("xlsx", "xls", "ods"):
            for content in ("%%%", b64encode(b"Corrupt workbook").decode("ascii"), "YWJj\n"):
                with self.subTest(kind=kind, content=content):
                    value = recipe(kind) | {"sample_content": content}
                    self.assertEqual(self.admin.post("/api/v1/recipes/preview", json=value).status_code, 400)
                    self.assertEqual(self.inspect(value).status_code, 400)
                    self.assertEqual(self.save(value).status_code, 400)
            self.assertEqual(self.get("Spreadsheet " + kind).status_code, 404)
        wrong = recipe("ods") | {"template_type": "xlsx", "file_extension": ".xlsx"}
        self.assertEqual(self.admin.post("/api/v1/recipes/preview", json=wrong).status_code, 400)
        self.assertEqual(self.inspect(recipe("xlsx"), offset=-1).status_code, 400)
        self.assertEqual(self.inspect(recipe("xlsx"), limit=0).status_code, 400)

    def test_member_sample_read_rechecks_membership_before_returning_binary_data(self):
        raw = workbook("xlsx")
        (self.runtime.paths.projects / "Fixture" / "sample.xlsx").write_bytes(raw)
        url = f"/api/v1/projects/{self.project}/recipe-sources/content?source_key=sample.xlsx"
        self.assertEqual(self.member.get(url).status_code, 200)
        original = self.runtime.recipe_sources.storage.read

        def revoke(*args):
            result = original(*args)
            fixture.data().revoke(2, "Fixture")
            return result

        with patch.object(self.runtime.recipe_sources.storage, "read", side_effect=revoke):
            result = self.member.get(url)
        self.assertEqual(result.status_code, 404)
        self.assertNotIn("content", result.json)

    def test_inspection_rechecks_current_admin_after_workbook_parsing(self):
        from scriptneko.formats.spreadsheet import inspect_spreadsheet

        def revoke(*args, **kwargs):
            result = inspect_spreadsheet(*args, **kwargs)
            fixture.data().active(1, False)
            return result

        with patch("scriptneko.formats.spreadsheet.inspect_spreadsheet", side_effect=revoke):
            response = self.inspect(recipe("xlsx"))
        self.assertEqual(response.status_code, 401)
        self.assertNotIn("rows", response.json)
        self.assertNotIn("sheets", response.json)

    def test_gender_from_spreadsheet_reaches_ai_request_without_character_records(self):
        from scriptneko.domain.translation import build_request
        context = self.runtime.project_configuration.context(self.project)
        self.assertEqual(context["characters"], [])
        for kind in FORMATS:
            with self.subTest(kind=kind):
                value = recipe(kind)
                value["config"].pop("gender_map")
                saved = self.save(value)
                self.assertEqual(saved.status_code, 200, saved.json)
                key = "gender." + kind
                path = self.runtime.paths.projects / "Fixture" / key
                path.write_bytes(workbook(kind))
                units = self.runtime.templates.get_template(value["name"]).extract_texts(path)
                request = build_request(units, {}, key, "synthetic-batch", context, project_id=self.project)
                self.assertIn("one::SPEAKER_FEMALE::" + ROWS[0][1], request.user)
                self.assertIn("two::SPEAKER_MALE::" + ROWS[1][1], request.user)

    def test_zip_wizard_import_and_editor_export_support_all_four_spreadsheet_formats(self):
        values = {kind: recipe(kind) for kind in FORMATS}
        for value in values.values():
            response = self.save(value)
            self.assertEqual(response.status_code, 200, response.json)
        stream = BytesIO()
        with ZipFile(stream, "w") as archive:
            for kind in FORMATS:
                archive.writestr("dialogues/scene." + kind, workbook(kind))
        response = self.admin.post("/api/v1/projects/imports", data={
            "name": "Spreadsheet project", "folder": "SpreadsheetProject", "upload_id": uuid4().hex,
            "file": (BytesIO(stream.getvalue()), "project.zip")})
        self.assertEqual(response.status_code, 201, response.json)
        files = ["dialogues/scene." + kind for kind in FORMATS]
        self.assertEqual(response.json["files"], sorted(files))
        base = response.headers["Location"]
        result = self.admin.post(base + "/finalize", json={"templates": [value["name"] for value in values.values()]})
        self.assertEqual(result.status_code, 200, result.json)
        project = result.json["id"]
        for kind in FORMATS:
            with self.subTest(kind=kind):
                key = "dialogues/scene." + kind
                original = (self.runtime.paths.projects / "SpreadsheetProject" / key).read_bytes()
                preview = self.admin.post(base + "/import-plans", json={"source_key": key})
                self.assertEqual(preview.status_code, 200, preview.json)
                plan = preview.json["plan"]
                choices = {change["key"]: "import" for change in plan["changes"]}
                imported = self.admin.post(base + "/import-plans/" + plan["id"] + "/apply", json={"choices": choices})
                self.assertEqual(imported.status_code, 200, imported.json)
                entries = self.runtime.editing.entries(project, plan["document_id"])
                first = next(row for row in entries if row["source_text"] == ROWS[0][1])
                edited = fixture.patch_entry(self.admin, "SpreadsheetProject", dict(
                    id=first["id"], expected_revision=first["revision"], operation_id=uuid4().hex,
                    content="Translated <literal> & result"))
                self.assertEqual(edited.status_code, 200, edited.json)
                output = self.runtime.paths.projects / "SpreadsheetProject" / "output" / key
                self.assertTrue(output.is_file(), "The edit outbox must render a binary spreadsheet")
                document = self.runtime.templates.registry.parse(kind, output.read_bytes(), values[kind]["config"])
                self.assertEqual(document.units[0].target, "Translated <literal> & result")
                self.assertEqual(document.units[1].target, "Existing translation")
                self.assertEqual(document.units[0].source, ROWS[0][1])
                self.assertEqual((self.runtime.paths.projects / "SpreadsheetProject" / key).read_bytes(), original)
        with self.admin.get(fixture.export_url("SpreadsheetProject")) as exported:
            self.assertEqual(exported.status_code, 200)
            with ZipFile(BytesIO(exported.data)) as archive:
                self.assertEqual(sorted(archive.namelist()), sorted(files))
                for kind in FORMATS:
                    document = self.runtime.templates.registry.parse(kind, archive.read("dialogues/scene." + kind), values[kind]["config"])
                    self.assertEqual(document.units[0].target, "Translated <literal> & result")


class LocalSpreadsheetRecipeTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamSpreadsheetRecipeTests(Scenarios, fixture.AppTestCase):
    profile = "team"
