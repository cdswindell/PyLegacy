"""Generated Tk buttons files retain their historical wildcard imports."""


def test_wildcard_import_includes_lazy_gui_and_hardware_exports():
    namespace = {}
    exec("from src.pytrain import *", namespace)
    for name in ("EngineGui", "AccessoriesGui", "Controller", "GpioHandler", "Block"):
        assert isinstance(namespace[name], type), name
    assert callable(namespace["main"])
