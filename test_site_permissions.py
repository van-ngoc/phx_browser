import unittest
from unittest.mock import Mock

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, WebKit2

from play_media import SitePermissions, access_css, is_private_host


class SitePermissionsTests(unittest.TestCase):
    def test_private_host_detection(self):
        self.assertTrue(is_private_host("localhost"))
        self.assertTrue(is_private_host("127.0.0.1"))
        self.assertTrue(is_private_host("192.168.1.25"))
        self.assertTrue(is_private_host("imprimante.local"))
        self.assertFalse(is_private_host("www.youtube.com"))
        self.assertFalse(is_private_host("duckduckgo.com"))

    def test_policy_parsing_and_autoplay(self):
        sp = SitePermissions(WebKit2, Gtk)
        sp.configure("200210212|10|youtube.com,autoplay,2;example.org,location,1")
        self.assertTrue(sp.block_popups)
        self.assertFalse(sp.warn_extensions)
        self.assertEqual(sp.policy_for("www.example.org", "location"), 1)
        self.assertEqual(sp.policy_for("other.org", "location"), 2)
        self.assertEqual(sp.autoplay_policy("other.org"), WebKit2.AutoplayPolicy.ALLOW)
        self.assertEqual(sp.autoplay_policy("www.youtube.com"), WebKit2.AutoplayPolicy.DENY)

    def test_popup_and_lan_blocking(self):
        sp = SitePermissions(WebKit2, Gtk)
        sp.configure("000200000|11|trusted.org,popups,1")
        downloads = Mock()
        downloads.decide.return_value = False

        # Popup sans geste utilisateur bloquée sur site standard, autorisée sur exception
        view = Mock()
        view.get_uri.return_value = "https://ads.example.com/"
        decision = Mock()
        decision.get_navigation_action.return_value.is_user_gesture.return_value = False
        self.assertTrue(sp.decide_navigation(view, decision, WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION, downloads))
        decision.ignore.assert_called_once()

        # Accès d'un site public vers le réseau local bloqué quand local_network=2
        lan_dec = Mock()
        lan_dec.get_navigation_action.return_value.get_request.return_value.get_uri.return_value = "http://192.168.1.1/admin"
        self.assertTrue(sp.decide_navigation(view, lan_dec, WebKit2.PolicyDecisionType.NAVIGATION_ACTION, downloads))
        lan_dec.ignore.assert_called_once()


if __name__ == "__main__":
    unittest.main()
