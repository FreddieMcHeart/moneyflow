# MoneyFlow for iPhone and iPad

The app opens the pages of your own MoneyFlow server in a web view and signs in to Google's proxy in front of it. It needs iOS 17 and Xcode 26 or newer.

- `MoneyFlowKit`: the settings, the sign-in token, the requests to the server and the rules for links. It has no screens, its tests run on the Mac
- `MoneyFlow`: the app, with the web view and the native cards
- `MoneyFlowUITests`: tests of the app in a simulator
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
| `MF_BUNDLE_ID` | the bundle id, `com.example.moneyflow` when empty |
| `MF_TEAM` | the Apple team that signs the app for a device, not needed for a simulator |

When `MF_HOST` or `MF_GOOGLE_CLIENT_ID` is missing, the app starts with a card that names it.

## Tests

The package:

```bash
cd ios/MoneyFlowKit && swift test
```

The stub proxy:

```bash
cd ios/tools && python3 -m unittest test_stub_proxy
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

GitHub runs the package's and the stub's tests, and only builds the app and its UI tests.
