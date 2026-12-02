import json
from unittest.mock import Mock, patch

import fitz
import pytest

import linkrot
from linkrot.archive import archive_links
from linkrot.cli import exit_with_error, main, print_to_console
from linkrot.colorprint import ENDC, FAIL, colorprint
from linkrot.downloader import check_refs, download_urls, get_status_code
from linkrot.retraction import _print_retraction_results
from linkrot.terminal import escape_controls
from linkrot.threadpool import ThreadPool


PAYLOAD = "café\x1b]52;c;Zm9v\x07\x1b[2J\x9b2J\r\x7f"
SAFE = r"café\x1b]52;c;Zm9v\x07\x1b[2J\x9b2J\x0d\x7f"


def test_escape_controls_preserves_layout_only_when_requested():
    controls = "".join(map(chr, list(range(32)) + list(range(127, 160))))
    assert escape_controls(controls) == "".join(
        "\\x{:02x}".format(ord(c)) for c in controls
    )
    assert escape_controls(PAYLOAD + "\n\t", True) == SAFE + "\n\t"


def test_console_and_colorprint(capsys):
    print_to_console(PAYLOAD + "\n\ttext")
    colorprint(FAIL, PAYLOAD)
    assert capsys.readouterr().out == SAFE + "\n\ttext\n" + FAIL + SAFE + ENDC + "\n"


@pytest.mark.parametrize("option", [[], ["-v"], ["-t"], ["-j"]])
def test_cli_output_and_file_preserve_data(option, tmp_path, capsys):
    pdf = Mock()
    pdf.get_metadata.return_value = {"title": PAYLOAD}
    pdf.get_references_count.return_value = 1
    pdf.get_references_as_dict.return_value = {"pdf": [PAYLOAD]}
    pdf.get_text.return_value = PAYLOAD + "\ntext"
    pdf.summary = {"metadata": {"title": PAYLOAD}, "references": [PAYLOAD]}
    with patch("linkrot.linkrot", return_value=pdf):
        with patch("sys.argv", ["linkrot", "document.pdf"] + option):
            main()
        console = capsys.readouterr().out
        assert "\x1b" not in console
        assert "\x07" not in console
        if option == ["-j"]:
            assert json.loads(console) == pdf.summary
        else:
            assert SAFE in console
        output_file = tmp_path / "output"
        with patch("sys.argv", ["linkrot", "document.pdf"] + option +
                   ["-o", str(output_file)]):
            main()
        raw = output_file.read_bytes().decode("utf-8")
        if option == ["-j"]:
            assert json.loads(raw) == pdf.summary
        else:
            assert PAYLOAD in raw


def test_real_pdf_annotation_is_escaped(tmp_path, capsys):
    path = tmp_path / "hostile.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Normal text")
    page.insert_link({
        "kind": fitz.LINK_URI, "from": fitz.Rect(50, 50, 150, 80),
        "uri": "https://example.com/evil\x07.pdf",
    })
    doc.save(str(path))
    doc.close()
    pdf = linkrot.linkrot(str(path))
    assert "\x07" in next(iter(pdf.get_references())).ref
    with patch("sys.argv", ["linkrot", str(path), "-v"]):
        main()
    output = capsys.readouterr().out
    assert "\x07" not in output
    assert r"\x07" in output


def test_link_checks_and_download_messages(tmp_path, capsys):
    ref = Mock(ref="https://example.com/" + PAYLOAD, page=1)
    with patch("linkrot.downloader.get_status_code", return_value=PAYLOAD):
        result = check_refs([ref])
    output = capsys.readouterr().out
    assert PAYLOAD in result
    assert output.count(SAFE) >= 2
    assert "\x07" not in output
    with patch("linkrot.downloader.urlopen", side_effect=ValueError(PAYLOAD)):
        assert get_status_code(ref.ref) is None
    assert SAFE in capsys.readouterr().out
    with patch("linkrot.downloader.urlopen", side_effect=ValueError(PAYLOAD)):
        download_urls([ref.ref], str(tmp_path))
    output = capsys.readouterr().out
    assert SAFE in output
    assert "\x07" not in output


def test_archive_retraction_and_errors(capsys):
    ref = Mock(ref="https://example.com/" + PAYLOAD)
    with patch("linkrot.archive.requests.get", side_effect=ValueError(PAYLOAD)):
        archive_links([ref])
    assert SAFE in capsys.readouterr().out
    results = {PAYLOAD: {"title": PAYLOAD, "journal": PAYLOAD, "reason": PAYLOAD,
                         "retraction_date": PAYLOAD, "notice_url": PAYLOAD,
                         "error": PAYLOAD}}
    summary = {"total_checked": 1, "clean_count": 0, "retracted_count": 1,
               "error_count": 1, "retracted_dois": [PAYLOAD], "error_dois": [PAYLOAD]}
    _print_retraction_results(results, summary)
    output = capsys.readouterr().out
    assert output.count(SAFE) == 8
    assert "\x07" not in output
    with pytest.raises(SystemExit):
        exit_with_error(1, PAYLOAD)
    assert SAFE in capsys.readouterr().err
    pool = ThreadPool(1)
    pool.add_task(lambda: (_ for _ in ()).throw(ValueError(PAYLOAD)))
    pool.wait_completion()
    assert SAFE in capsys.readouterr().out
