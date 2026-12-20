"""Keep workbook recipe and authoring DTO schemas aligned with runtime contracts."""
from base64 import b64encode
from copy import deepcopy
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator, ValidationError

from scriptneko.formats.contracts import FormatError
from scriptneko.formats.recipes import validate_recipe
from scriptneko.formats.spreadsheet import inspect_spreadsheet
from scriptneko.services.recipe_samples import decode_sample
from test_spreadsheet_recipes import workbook


ROOT = Path(__file__).resolve().parents[1]


class SpreadsheetSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recipe = json.loads((ROOT / "schemas/format-recipe.schema.json").read_text(encoding="utf-8"))
        cls.recipes = json.loads((ROOT / "schemas/recipes.openapi.json").read_text(encoding="utf-8"))
        cls.previews = json.loads((ROOT / "schemas/recipe-previews.openapi.json").read_text(encoding="utf-8"))
        cls.sources = json.loads((ROOT / "schemas/recipe-sources.openapi.json").read_text(encoding="utf-8"))

    def definition(self, kind):
        return dict(schema_version=2, name="Workbook", file_extension="." + kind,
                    template_type=kind, config=dict(sheet_name="Dialogues", has_header=True,
                    id_column=0, text_column=1, speaker_column=2, gender_column=3,
                    target_column=4), sample_content=b64encode(workbook(kind)).decode("ascii"))

    def validators(self):
        yield Draft202012Validator(self.recipe)
        yield Draft202012Validator({"$ref": "#/components/schemas/Recipe", "components": self.recipes["components"]})
        yield Draft202012Validator(self.previews["paths"]["/api/v1/recipes/preview"]["post"]["requestBody"]["content"]["application/json"]["schema"])

    def test_all_recipe_surfaces_accept_one_workbook_contract(self):
        for kind in ("xlsx", "xls", "ods"):
            value = self.definition(kind)
            for validator in self.validators():
                with self.subTest(kind=kind, schema=validator.schema.get("$id", "api")):
                    validator.validate(value)
            validate_recipe({key: data for key, data in value.items() if key != "sample_content"})
            positional = deepcopy(value)
            positional["config"].update(id_mode="row", gender_column=None)
            del positional["config"]["id_column"]
            for validator in self.validators():
                validator.validate(positional)
            validate_recipe(positional)

    def test_unknown_binary_options_and_missing_mapping_fail_consistently(self):
        for kind in ("xlsx", "xls", "ods"):
            for missing in ("sheet_name", "text_column", "gender_column", "id_column"):
                value = self.definition(kind)
                del value["config"][missing]
                for validator in self.validators():
                    with self.assertRaises(ValidationError, msg=kind + " " + missing):
                        validator.validate(value)
                with self.assertRaises(FormatError):
                    validate_recipe(value)
            for option in ({"encoding": "utf-8"}, {"unused_option": True}, {"target_column": -1}):
                value = self.definition(kind)
                value["config"].update(option)
                for validator in self.validators():
                    with self.assertRaises(ValidationError):
                        validator.validate(value)
                with self.assertRaises(FormatError):
                    validate_recipe(value)

    def test_xls_physical_limits_match_runtime(self):
        for option in ({"target_column": 256}, {"header_row": 65537}, {"start_row": 65537}):
            value = self.definition("xls")
            value["config"].update(option)
            for validator in self.validators():
                with self.assertRaises(ValidationError):
                    validator.validate(value)
            with self.assertRaises(FormatError):
                validate_recipe(value)
        value = self.definition("xlsx")
        value["config"].update(target_column=256, start_row=65537)
        for validator in self.validators():
            validator.validate(value)
        validate_recipe(value)

    def test_binary_samples_and_inspection_match_public_dtos(self):
        for kind in ("xlsx", "xls", "ods"):
            raw = workbook(kind)
            sample = decode_sample(raw, template_type=kind)
            Draft202012Validator({"$ref": "#/components/schemas/Sample", "components": self.previews["components"]}).validate(sample)
            source = dict(project_id="a" * 32, source_key="dialogues." + kind, **sample)
            Draft202012Validator({"$ref": "#/components/schemas/Sample", "components": self.sources["components"]}).validate(source)
            grid = inspect_spreadsheet(raw, kind, {"has_header": True}, offset=1, limit=2)
            Draft202012Validator({"$ref": "#/components/schemas/Inspection", "components": self.previews["components"]}).validate(grid)
            self.assertEqual(grid["rows"][0]["row_number"], 3)


if __name__ == "__main__":
    unittest.main()
