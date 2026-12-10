"""Keep tests requiring the retained Tk GUI explicitly opt-in."""


def pytest_addoption(parser):
    parser.addoption("--tk-gui", action="store_true", help="Include the retained Tk GUI tests")


def pytest_ignore_collect(collection_path, config):
    if config.getoption("--tk-gui"):
        return None
    relative = collection_path.relative_to(config.rootpath)
    tk_cli = {"tests/cli/test_make_gui.py", "tests/cli/test_pycab.py", "tests/cli/test_pycab_startup_update.py"}
    if relative.parts[:2] == ("tests", "gui") or relative.as_posix() in tk_cli:
        return True
    return None
