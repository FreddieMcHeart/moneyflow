# MoneyFlow for iPhone and iPad

The app opens the pages of your own MoneyFlow server in a web view and signs in to Google's proxy in front of it. It needs iOS 17 and Xcode 26 or newer.

- `MoneyFlowKit`: the settings, the sign-in token, the requests to the server and the rules for links. It has no screens, its tests run on the Mac
- `MoneyFlow`: the app, with the web view and the native cards
- `MoneyFlowUITests`: tests of the app in a simulator
- `install.command`: builds the app and puts it on your iPhone or iPad
- `tools/stub_proxy.py`: plays Google's proxy in front of a local demo server, for the UI tests

## Lock and sign-in

The app opens only after Face ID, Touch ID or the device's passcode, and loads nothing before that. It asks again after more than a minute in the background. A device with no passcode can't open it. In the app switcher a cover with the logo hides the pages.

On the first run the app shows a "Sign in with Google" button, which opens the system's sign-in window. The token is kept in the Keychain. A long press on the icon has "Sign out".

## Settings

Copy `Config/Local.xcconfig.example` to `Config/Local.xcconfig` and put your values there. Git ignores that file.

| Setting | What it is |
|---|---|
| `MF_HOST` | the host of your MoneyFlow, with no `https://` |
| `MF_GOOGLE_CLIENT_ID` | the OAuth client of type iOS that the app signs in with |
| `MF_BUNDLE_ID` | the bundle id, `com.example.moneyflow` when empty. A device needs your own one: Apple gives each id to one account |
| `MF_TEAM` | the Apple team that signs the app for a device, not needed for a simulator |

When `MF_HOST` or `MF_GOOGLE_CLIENT_ID` is missing, the app starts with a card that names it.

## Put it on your iPhone or iPad

You need a Mac with Xcode, your MoneyFlow [on Google Cloud](../deploy/gcp/README.md) and an Apple Account. A free one is enough.

Once:

1. Pick a bundle id of your own, for example `com.example.yourname.moneyflow`
2. In the Google Cloud console make an OAuth client of type iOS with that bundle id. Put its id in `programmatic_clients` of your Terraform settings and apply, as [the cloud README](../deploy/gcp/README.md) says
3. In Xcode: Settings > Apple Accounts, sign in, open the account, Manage Certificates, "+", Apple Development
4. Fill in `Config/Local.xcconfig`. `MF_TEAM` is the 10 characters that this prints after `OU=`:

   ```bash
   security find-certificate -c "Apple Development" -p | openssl x509 -noout -subject
   ```

5. Connect the device with a cable, unlock it and tap Trust. On the device turn on Settings > Privacy & Security > Developer Mode. It restarts. The switch shows up after the device has been connected to Xcode (Window > Devices and Simulators). The device needs a passcode, the app doesn't open without one

Then, and each time you want a new build:

1. Double-click `ios/install.command` in Finder, or run it in a terminal. With more than one device in reach it asks which one, or put the name after the command: `ios/install.command "My iPad"`
2. The first time only, on the device: Settings > General > VPN & Device Management, your Apple Account, Trust. Then open MoneyFlow and sign in

After the first time the cable isn't needed, the same Wi-Fi as the Mac is enough.

### The 7 days of a free account

An app signed with a free Apple Account opens for 7 days, then it stops. Your data is on your server, so nothing is lost. Run `install.command` again, before that day or after it: the 7 days start over, and it prints the new date. With a paid account the same script gives a year.

## Tests

The package:

```bash
cd ios/MoneyFlowKit && swift test
```

The stub proxy and the install script:

```bash
cd ios/tools && python3 -m unittest test_stub_proxy test_install
```

The app in a simulator needs a demo server behind the stub. Build the web UI first (`npm ci && npm run build` in `web/`), then with an empty MongoDB database in `MONEYFLOW_DATABASE_URL`, from the root of the repository:

```bash
uv run python -m moneyflow migrate --demo --db "$MONEYFLOW_DATABASE_URL"
uv run python -m moneyflow not-live --db "$MONEYFLOW_DATABASE_URL" --address https://example.com/moneyflow
MONEYFLOW_AUTH=local uv run python -m moneyflow serve --port 8871 --db "$MONEYFLOW_DATABASE_URL"
```

`not-live` marks the database as a copy, which gives the pages the outside link that one test opens. It also stops all changes to the data. Without it that test is skipped, and `not-live --undo` takes it back.

In a second terminal:

```bash
python3 ios/tools/stub_proxy.py --port 8872 --to 8871
```

In a third one:

```bash
cd ios
xcodebuild test -project MoneyFlow.xcodeproj -scheme MoneyFlow \
  -destination 'platform=iOS Simulator,name=iPhone 18 Pro' \
  CODE_SIGNING_ALLOWED=NO MF_HOST= MF_GOOGLE_CLIENT_ID=
```

The empty `MF_HOST=` and `MF_GOOGLE_CLIENT_ID=` matter: one test checks the card for a missing setting.

To look at the app by hand against the same server, add the launch arguments `-localServer 8872 -stubToken stub-token` to the scheme in Xcode. They work only in a debug build. The lock stays on: in the simulator choose Features → Face ID → Enrolled, then Matching Face when the app asks.

The UI tests do the same by themselves: they enrol Face ID (Touch ID on an iPad) and send the match through the simulator's `com.apple.BiometricKit` notifications.

GitHub runs the package's, the stub's and the install script's tests, and only builds the app and its UI tests.
