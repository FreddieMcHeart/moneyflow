#!/usr/bin/python3
"""Builds MoneyFlow and installs it on your iPhone or iPad.

Double-click it in Finder, or run it in a terminal:

    ios/install.command            the device in reach, it asks when there are more
    ios/install.command "My iPad"  a device by its name

It reads your settings from Config/Local.xcconfig. README.md has the first-time steps.
"""
import datetime
import json
import pathlib
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile

IOS = pathlib.Path(__file__).resolve().parent
SETTINGS = IOS / "Config/Local.xcconfig"
BUILD = IOS / "DerivedData/install"
APP = BUILD / "Build/Products/Release-iphoneos/MoneyFlow.app"
PROFILES = pathlib.Path.home() / "Library/Developer/Xcode/UserData/Provisioning Profiles"


def read_settings():
    if not SETTINGS.exists():
        sys.exit(f"No settings yet: copy {SETTINGS}.example to Local.xcconfig and put your values there.")
    found = dict(re.findall(r"^[ \t]*(\w+)[ \t]*=[ \t]*(.*?)[ \t]*(?://.*)?$", SETTINGS.read_text(), re.M))
    for name in ("MF_HOST", "MF_GOOGLE_CLIENT_ID", "MF_BUNDLE_ID", "MF_TEAM"):
        if not found.get(name):
            sys.exit(f"{name} is empty in {SETTINGS}. README.md says what it is.")
    return found


def find_device(wanted):
    with tempfile.NamedTemporaryFile(suffix=".json") as out:
        listed = subprocess.run(
            ["xcrun", "devicectl", "list", "devices", "--json-output", out.name],
            stdout=subprocess.DEVNULL,
        )
        if listed.returncode:
            sys.exit("Xcode can't list the devices, see the error above.")
        devices = json.load(open(out.name))["result"]["devices"]
    near = [
        d for d in devices
        if d["hardwareProperties"].get("reality") == "physical"
        and d["hardwareProperties"].get("platform") == "iOS"
        and d["connectionProperties"].get("tunnelState") != "unavailable"
    ]
    names = ", ".join(d["deviceProperties"]["name"] for d in near)
    if wanted:
        # Apple writes the name with a curly apostrophe, a keyboard gives the straight one.
        near = [
            d for d in near
            if wanted.replace("’", "'")
            in (d["deviceProperties"]["name"].replace("’", "'"), d["hardwareProperties"]["udid"])
        ]
        if not near:
            sys.exit(f"{wanted} isn't in reach. In reach now: {names or 'nothing'}.")
    if not near:
        sys.exit("No iPhone or iPad in reach. Unlock it and connect the cable, or join the Mac's Wi-Fi.")
    if len(near) > 1:
        for number, device in enumerate(near, 1):
            print(f"{number}. {device['deviceProperties']['name']}")
        print(f"Which one, 1 to {len(near)}? ", end="", flush=True)
        answer = sys.stdin.readline().strip()
        if answer not in map(str, range(1, len(near) + 1)):
            sys.exit("\nNothing installed: that isn't one of the numbers.")
        near = [near[int(answer) - 1]]
    [device] = near
    if device["deviceProperties"].get("developerModeStatus") == "disabled":
        sys.exit("Developer Mode is off: on the device, Settings > Privacy & Security > Developer Mode.")
    return device["deviceProperties"]["name"], device["hardwareProperties"]["udid"]


def read_profile(path):
    text = subprocess.run(["security", "cms", "-D", "-i", str(path)], capture_output=True).stdout
    try:
        return plistlib.loads(text)
    except Exception:  # a file that isn't a profile
        return {}


def seven_day_profiles(app_id):
    """The cached profiles of a free Apple account for this app.

    Xcode signs with a cached profile while it's valid, so without this the new build would stop
    working on the same day as the old one.
    """
    for path in PROFILES.glob("*.mobileprovision"):
        profile = read_profile(path)
        if (
            profile.get("TimeToLive", 365) <= 7
            and profile.get("Entitlements", {}).get("application-identifier") == app_id
        ):
            yield path


def build(udid, app_id):
    with tempfile.TemporaryDirectory() as aside:
        moved = [(path, shutil.move(str(path), aside)) for path in list(seven_day_profiles(app_id))]
        built = False
        try:
            done = subprocess.run(
                [
                    "xcodebuild", "build",
                    "-project", str(IOS / "MoneyFlow.xcodeproj"),
                    "-scheme", "MoneyFlow",
                    "-configuration", "Release",
                    "-destination", f"id={udid}",
                    "-derivedDataPath", str(BUILD),
                    "-allowProvisioningUpdates",
                ],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
            )
            built = done.returncode == 0
        finally:  # also after Ctrl-C
            if not built:
                for path, kept in moved:
                    shutil.move(kept, str(path))
        if built:
            return
    BUILD.mkdir(parents=True, exist_ok=True)
    log = BUILD / "build.log"
    log.write_text(done.stdout)
    errors = dict.fromkeys(line.strip() for line in done.stdout.splitlines() if "error:" in line)
    sys.exit("\n".join([*errors, f"The build failed. The whole log: {log}"]))


def main():
    settings = read_settings()
    name, udid = find_device(sys.argv[1] if len(sys.argv) > 1 else None)
    print(f"Building MoneyFlow for {name}, the first time takes a few minutes...", flush=True)
    build(udid, f"{settings['MF_TEAM']}.{settings['MF_BUNDLE_ID']}")
    print("Installing...", flush=True)
    install = ["xcrun", "devicectl", "device", "install", "app", "--device", udid, str(APP)]
    if subprocess.run(install, stdout=subprocess.DEVNULL).returncode:
        sys.exit(f"{name} didn't take the app, see the error above. Unlock the device and try again.")
    until = read_profile(APP / "embedded.mobileprovision").get("ExpirationDate")
    print(f"Done, MoneyFlow is on {name}.")
    if until:
        local = until.replace(tzinfo=datetime.timezone.utc).astimezone()
        print(f"It works until {local:%d %B %Y %H:%M}. Run this again before that day or after it.")


if __name__ == "__main__":
    main()
