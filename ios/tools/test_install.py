"""Tests of ../install.command with fake Xcode tools. Run: python3 -m unittest test_install"""
import datetime
import json
import pathlib
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "install.command"
BUNDLE = "com.example.test.moneyflow"
TEAM = "ABCDE12345"
PROFILES = "Library/Developer/Xcode/UserData/Provisioning Profiles"

# One fake for every tool: writes its call down, then does what the real one does to the disk.
FAKE = """#!{python}
import json, os, pathlib, shutil, signal, sys, time
home = pathlib.Path(os.environ["HOME"])
name, args = pathlib.Path(sys.argv[0]).name, sys.argv[1:]
with open(home / "calls", "a") as calls:
    calls.write(json.dumps([name] + args) + "\\n")
if name == "security":
    sys.stdout.write(pathlib.Path(args[args.index("-i") + 1]).read_text())
elif name == "xcrun" and args[:3] == ["devicectl", "list", "devices"]:
    shutil.copy(home / "devices.json", args[args.index("--json-output") + 1])
elif name == "xcrun" and "install" in args:
    sys.exit(int(os.environ.get("INSTALL_EXIT", "0")))
elif name == "xcodebuild":
    left = sorted(p.name for p in (home / "{profiles}").glob("*"))
    (home / "profiles_at_build").write_text(json.dumps(left))
    if "INTERRUPT" in os.environ:
        os.kill(os.getppid(), signal.SIGINT)
        time.sleep(1)
    if os.environ.get("BUILD_EXIT", "0") != "0":
        print("note: a line of noise")
        print("error: No Accounts: Add a new account in Accounts settings.")
        sys.exit(int(os.environ["BUILD_EXIT"]))
    out = pathlib.Path(args[args.index("-derivedDataPath") + 1])
    app = out / "Build/Products/Release-iphoneos/MoneyFlow.app"
    app.mkdir(parents=True)
    shutil.copy(home / "new_profile", app / "embedded.mobileprovision")
"""


def device(name, udid, reality="physical", tunnel="connected", developer="enabled"):
    return {
        "deviceProperties": {"name": name, "developerModeStatus": developer},
        "hardwareProperties": {"udid": udid, "platform": "iOS", "reality": reality},
        "connectionProperties": {"tunnelState": tunnel},
    }


def profile(bundle=BUNDLE, days=7):
    return plistlib.dumps(
        {
            "TimeToLive": days,
            "ExpirationDate": datetime.datetime(2030, 5, 17, 12, 0),
            "Entitlements": {"application-identifier": f"{TEAM}.{bundle}"},
        }
    )


IPAD = device("Test iPad", "UDID-IPAD")
PHONE = device("Test iPhone", "UDID-PHONE")
AWAY = device("Away", "UDID-AWAY", reality="", tunnel="unavailable")
SIMULATOR = device("Sim", "UDID-SIM", reality="simulated", tunnel="disconnected")


class Install(unittest.TestCase):
    def setUp(self):
        # A space in the path, as in many home folders.
        self.home = pathlib.Path(tempfile.mkdtemp()) / "a home"
        self.addCleanup(shutil.rmtree, self.home.parent)
        self.ios = self.home / "ios"
        (self.ios / "Config").mkdir(parents=True)
        (self.home / PROFILES).mkdir(parents=True)
        shutil.copy(SCRIPT, self.ios / "install.command")
        self.settings(MF_HOST="m.example.com", MF_GOOGLE_CLIENT_ID="x", MF_BUNDLE_ID=BUNDLE, MF_TEAM=TEAM)
        self.devices(IPAD, AWAY, SIMULATOR)
        (self.home / "new_profile").write_bytes(profile())
        tools = self.home / "bin"
        tools.mkdir()
        for name in ("xcrun", "xcodebuild", "security"):
            (tools / name).write_text(FAKE.format(python=sys.executable, profiles=PROFILES))
            (tools / name).chmod(0o755)

    def settings(self, **values):
        lines = "".join(f"{key} = {value}\n" for key, value in values.items())
        (self.ios / "Config/Local.xcconfig").write_text("// a comment\n" + lines)

    def devices(self, *found):
        (self.home / "devices.json").write_text(json.dumps({"result": {"devices": found}}))

    def run_script(self, *args, answer="", **env):
        env = {"HOME": str(self.home), "PATH": f"{self.home / 'bin'}:/usr/bin:/bin", "TZ": "UTC", **env}
        done = subprocess.run(
            [sys.executable, str(self.ios / "install.command"), *args],
            env=env, cwd="/", input=answer, capture_output=True, text=True, timeout=60,
        )
        return done.returncode, done.stdout + done.stderr

    def calls(self, tool, word=""):
        log = self.home / "calls"
        lines = log.read_text().splitlines() if log.exists() else []
        return [c for c in map(json.loads, lines) if c[0] == tool and (not word or word in c)]

    def assertStopped(self, result, text):
        code, out = result
        self.assertEqual(code, 1, out)
        self.assertIn(text, out)
        self.assertNotIn("Traceback", out)
        self.assertEqual(self.calls("xcrun", "install"), [])

    def test_builds_a_release_and_installs_it_on_the_one_device(self):
        code, out = self.run_script()
        self.assertEqual(code, 0, out)
        [build] = self.calls("xcodebuild")
        self.assertIn("id=UDID-IPAD", build)
        self.assertEqual(build[build.index("-configuration") + 1], "Release")
        self.assertIn("-allowProvisioningUpdates", build)
        [install] = self.calls("xcrun", "install")
        self.assertEqual(install[install.index("--device") + 1], "UDID-IPAD")
        self.assertTrue(install[-1].endswith("Release-iphoneos/MoneyFlow.app"), install)
        self.assertIn("Test iPad", out)

    def test_says_until_when_the_app_works(self):
        self.assertIn("17 May 2030 15:00", self.run_script(TZ="Europe/Kyiv")[1])

    def test_no_settings_file(self):
        (self.ios / "Config/Local.xcconfig").unlink()
        self.assertStopped(self.run_script(), "Local.xcconfig.example")

    def test_an_empty_setting_is_named(self):
        for name in ("MF_HOST", "MF_GOOGLE_CLIENT_ID", "MF_BUNDLE_ID", "MF_TEAM"):
            with self.subTest(name):
                values = dict(MF_HOST="h", MF_GOOGLE_CLIENT_ID="x", MF_BUNDLE_ID=BUNDLE, MF_TEAM=TEAM)
                self.settings(**{**values, name: ""})
                self.assertStopped(self.run_script(), name)

    def test_no_device_in_reach(self):
        self.devices(AWAY, SIMULATOR)
        self.assertStopped(self.run_script(), "No iPhone or iPad")

    def test_two_devices_and_no_answer(self):
        self.devices(IPAD, PHONE)
        result = self.run_script()
        self.assertStopped(result, "Test iPhone")
        self.assertIn("Test iPad", result[1])

    def test_two_devices_and_a_number(self):
        # A double click can't pass a name, so the script asks.
        self.devices(IPAD, PHONE)
        code, out = self.run_script(answer="2\n")
        self.assertEqual(code, 0, out)
        [install] = self.calls("xcrun", "install")
        self.assertEqual(install[install.index("--device") + 1], "UDID-PHONE")

    def test_two_devices_and_a_wrong_number(self):
        self.devices(IPAD, PHONE)
        for answer in ("0\n", "3\n", "x\n"):
            with self.subTest(answer):
                self.assertStopped(self.run_script(answer=answer), "1 to 2")

    def test_a_typed_apostrophe_matches_the_curly_one(self):
        self.devices(device("Anna’s iPad", "UDID-ANNA"), PHONE)
        code, out = self.run_script("Anna's iPad")
        self.assertEqual(code, 0, out)

    def test_the_named_device_gets_the_app(self):
        self.devices(IPAD, PHONE)
        code, out = self.run_script("Test iPhone")
        self.assertEqual(code, 0, out)
        [install] = self.calls("xcrun", "install")
        self.assertEqual(install[install.index("--device") + 1], "UDID-PHONE")

    def test_a_name_that_is_not_in_reach(self):
        self.assertStopped(self.run_script("Away"), "Away")

    def test_developer_mode_is_off(self):
        self.devices(device("Test iPad", "UDID-IPAD", developer="disabled"))
        self.assertStopped(self.run_script(), "Developer Mode")

    def test_the_seven_days_start_again(self):
        # Xcode keeps using the cached profile while it's valid, so the app would stop on the old date.
        saved = self.home / PROFILES
        (saved / "mine.mobileprovision").write_bytes(profile())
        (saved / "other_app.mobileprovision").write_bytes(profile(bundle="com.example.other"))
        (saved / "paid.mobileprovision").write_bytes(profile(days=365))
        (saved / "broken.mobileprovision").write_text("not a profile")
        code, out = self.run_script()
        self.assertEqual(code, 0, out)
        at_build = json.loads((self.home / "profiles_at_build").read_text())
        self.assertEqual(at_build, ["broken.mobileprovision", "other_app.mobileprovision", "paid.mobileprovision"])

    def test_a_failed_build_shows_the_error_and_puts_the_profile_back(self):
        mine = self.home / PROFILES / "mine.mobileprovision"
        mine.write_bytes(profile())
        self.assertStopped(self.run_script(BUILD_EXIT="65"), "No Accounts")
        self.assertEqual(mine.read_bytes(), profile())

    def test_a_stopped_build_puts_the_profile_back(self):
        mine = self.home / PROFILES / "mine.mobileprovision"
        mine.write_bytes(profile())
        code, out = self.run_script(INTERRUPT="1")
        self.assertNotEqual(code, 0, out)
        self.assertTrue(mine.exists())
        self.assertEqual(self.calls("xcrun", "install"), [])

    def test_a_failed_install(self):
        code, out = self.run_script(INSTALL_EXIT="1")
        self.assertEqual(code, 1, out)
        self.assertNotIn("Traceback", out)
        self.assertNotIn("17 May 2030", out)


if __name__ == "__main__":
    unittest.main()
