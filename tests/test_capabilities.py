import pytest

from apcore.capabilities import default_registry


def test_registry_uses_actual_tool_schemas_and_pins_versions():
    registry = default_registry()
    assert registry.keys() == {"read_file@v1", "write_file@v1", "read_file_chunk@v1", "summarize_sales_csv@v1", "merge_branch_outputs@v1", "model_generate_document@v1"}
    view = registry.get("write_file", "v1").view()
    assert "content" in view.input_schema["required"]
    assert view.side_effect == "local_write"
    assert view.output_schema == {"type":"string"}
    assert registry.validate_input("write_file", "v1", {"path":"report.txt", "content":"text"}).path == "report.txt"
    with pytest.raises(ValueError):
        registry.validate_input("write_file", "v1", {"path":"report.txt", "content":"text", "approved":True})
    with pytest.raises(ValueError):
        registry.get("write_file", "v2")
    with pytest.raises(ValueError):
        registry.register(registry.get("write_file", "v1"))
