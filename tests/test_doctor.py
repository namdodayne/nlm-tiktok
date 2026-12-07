import argparse, contextlib, io, os, unittest
from unittest import mock

from nlm_tiktok import doctor


class DoctorTest(unittest.TestCase):
    def run_doc(self, env, for_="buffer"):
        buf = io.StringIO()
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(buf):
            rc = doctor._doctor(argparse.Namespace(for_=for_, json=True))
        return rc, buf.getvalue()

    def test_env_never_printed(self):
        rc, out = self.run_doc({"BUFFER_API_KEY": "SUPERSECRET"})
        self.assertEqual(rc, 0)
        self.assertNotIn("SUPERSECRET", out)

    def test_unset(self):
        env = dict(os.environ)
        env.pop("BUFFER_API_KEY", None)
        with mock.patch.dict(os.environ, env, clear=True):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = doctor._doctor(argparse.Namespace(for_="buffer", json=True))
        self.assertEqual(rc, 1)
        self.assertIn("BUFFER_API_KEY", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
