import unittest
from unittest.mock import patch, MagicMock
from archivoclaro.network import validate_ip, local_address, detect_ip


class NetworkTests(unittest.TestCase):
    def test_valid_private_addresses(self):
        for address in ("192.168.20.4", "10.45.0.8", "172.16.4.2", "172.31.255.254"):
            self.assertEqual(validate_ip(address), address)

    def test_refuses_nonprivate_or_malformed(self):
        for address in ("0.0.0.0", "127.0.0.1", "8.8.8.8", "172.32.0.1", "169.254.1.2", "bad", "2001:db8::1"):
            with self.subTest(address=address), self.assertRaises(ValueError):
                validate_ip(address)

    @patch("archivoclaro.network.socket.socket")
    def test_refuses_nonlocal_ip(self, socket):
        socket.return_value.__enter__.return_value.bind.side_effect = OSError("not assigned")
        with self.assertRaises(ValueError):
            local_address("192.168.1.2")

    @patch("archivoclaro.network.local_address", side_effect=lambda value: value)
    @patch("archivoclaro.network.socket.socket")
    def test_route_is_redetected_on_every_call(self, socket, check):
        sock = socket.return_value.__enter__.return_value
        sock.getsockname.side_effect = [("192.168.1.9", 1), ("10.5.2.9", 2)]
        self.assertEqual(detect_ip(), "192.168.1.9")
        self.assertEqual(detect_ip(), "10.5.2.9")

    @patch("archivoclaro.network.candidates", return_value=["192.168.1.9", "10.5.2.9"])
    @patch("archivoclaro.network.socket.socket")
    def test_requires_choice_when_route_unavailable_and_ambiguous(self, socket, candidates):
        socket.return_value.__enter__.return_value.connect.side_effect = OSError("no route")
        with self.assertRaises(RuntimeError):
            detect_ip()


if __name__ == "__main__":
    unittest.main()
