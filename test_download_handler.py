from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from download_handler import Downloads, WebKit2, available_path


class DownloadTests(unittest.TestCase):
    def test_existing_file_and_path_components(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            original = root / "demo.txt"
            original.write_text("original")
            self.assertEqual(available_path(root, "../demo.txt"), root / "demo (1).txt")
            self.assertEqual(available_path(root, r"..\demo.txt"), root / "demo (1).txt")
            self.assertEqual(original.read_text(), "original")
            self.assertEqual(available_path(root, ".."), root / "telechargement")

    def test_pdf(self):
        downloads = Downloads(Mock())
        decision = Mock()
        response = decision.get_response.return_value
        response.get_mime_type.return_value = "application/pdf"
        response.get_http_headers.return_value = None
        downloads.decide(None, decision, WebKit2.PolicyDecisionType.RESPONSE)
        decision.use.assert_called_once()
        downloads.configure("", "01102010")
        downloads.decide(None, decision, WebKit2.PolicyDecisionType.RESPONSE)
        decision.download.assert_called_once()

    @patch("download_handler.prompt", return_value=-6)
    def test_cancel_unsupported(self, prompt):
        decision = Mock()
        decision.get_response.return_value.get_mime_type.return_value = "application/octet-stream"
        decision.get_response.return_value.get_http_headers.return_value = None
        decision.is_mime_type_supported.return_value = False
        Downloads(Mock()).decide(None, decision, WebKit2.PolicyDecisionType.RESPONSE)
        prompt.assert_called_once()
        decision.ignore.assert_called_once()
        decision.download.assert_not_called()
