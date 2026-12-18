import importlib.util
import pathlib

_spec = importlib.util.spec_from_file_location("secrets_scan", pathlib.Path(__file__).parents[1] / "scripts" / "secrets_scan.py")
secrets_scan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(secrets_scan)


def test_detects_real_shaped_keys_without_returning_them():
    fake_google = "AIza" + "A" * 35
    fake_studio = "AQ." + "b" * 30
    text = f"a = 1\nkey = '{fake_google}'\nGEMINI_API_KEY={fake_studio}\n"
    hits = secrets_scan.scan_text(text)
    assert (2, "google-api-key") in hits
    assert any(line == 3 for line, _ in hits)
    assert all(isinstance(kind, str) and fake_google not in kind and fake_studio not in kind for _, kind in hits)


def test_placeholders_and_normal_code_are_clean():
    text = "GEMINI_API_KEY=your-key-here\nSMTP_PASSWORD=\ntoken_count = 5\nvalue = os.environ['GEMINI_API_KEY']\n"
    assert secrets_scan.scan_text(text) == []
