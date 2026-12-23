import shutil
from uuid import uuid4

import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Keep pytest's files usable by every Windows account that runs the tests.

    Pytest makes its folders private to the account that creates them. Folders made
    here inherit the project's permissions, and each run has its own temporary folder.
    """
    folder = config.rootpath / ".pytest"
    (folder / "cache").mkdir(parents=True, exist_ok=True)
    if not config.option.basetemp:
        basetemp = folder / f"tmp-{uuid4().hex}"
        config.option.basetemp = basetemp
        config.add_cleanup(lambda: shutil.rmtree(basetemp, ignore_errors=True))
