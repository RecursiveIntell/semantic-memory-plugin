"""Load the standalone declarative schema without the Hermes runtime."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


class ConfigSchemaTests(unittest.TestCase):
    def test_dashboard_schema_declares_boolean_fields(self):
        # Minimal implementation of the documented host declaration interface.
        # The dashboard loads config_schema.py by path, not via the provider.
        plugins = types.ModuleType("plugins")
        memory = types.ModuleType("plugins.memory")
        schema_api = types.ModuleType("plugins.memory.config_schema")
        schema_api.KIND_BOOL = "bool"
        schema_api.KIND_NUMBER = "number"
        schema_api.KIND_TEXT = "text"
        schema_api.ProviderConfigSchema = types.SimpleNamespace
        schema_api.ProviderField = types.SimpleNamespace
        path = (Path(__file__).resolve().parents[1] / "plugin-provider"
                / "semantic-memory" / "config_schema.py")
        with patch.dict(sys.modules, {"plugins": plugins, "plugins.memory": memory,
                                     "plugins.memory.config_schema": schema_api}):
            spec = importlib.util.spec_from_file_location("dashboard_schema", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        fields = {field.key: field for field in module.CONFIG_SCHEMA.fields}
        self.assertEqual(module.CONFIG_SCHEMA.name, "semantic-memory")
        for key, default in (("ledger_enabled", "true"), ("routed_search", "true"),
                             ("capture_enabled", "false")):
            self.assertEqual(fields[key].kind, schema_api.KIND_BOOL)
            self.assertEqual(fields[key].default, default)


if __name__ == "__main__":
    unittest.main()
